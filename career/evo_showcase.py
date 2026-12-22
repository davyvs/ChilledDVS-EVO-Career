"""Driver pages (2026-12-22): a public page per driver who asks for one, and the weekly top list.

One file for two places, like evo_actions.py: the career engine (state, check, pages, me: next to evo_career.py) and
the website (site_*: next to server.py). Stdlib only, no money and no XP anywhere in here.

Off until career_config.json has "showcase": {"enabled": true}. Even then a driver has NO page until they switch it on
(/evo/me, action page_set): the last page_set entry of a driver in the ledger decides. The page's id is random, made
the first time and kept, so a shared link works again after off and on. It is not made from the Steam ID.
The fold does not know the kind page_set: an engine without this file, or with the switch off, ignores the entry.

Never on a page: Steam IDs, private keys, money, bets, fines, busts, police badges, the last time somebody was seen.
Where the numbers come from:
  km       what the website saw the app drive (the km of the car_use pieces, bounded per piece), or the job km when
           that is more; the server log has no distance, so driving without the app does not count.
  taxi     the stars of the rides of the week. A driver needs taxi_min_rides rated rides to be listed.
  clean    clean_min_km this week with no fine, no bust and no fake plate fitted. Only drivers who ticked the box: a
           name that is missing from the list then says nothing about fines.
  crew     jobs done by the members this week (the number the career board already shows).
The first three lists name only drivers whose page is on."""
import bisect
import html
import re
import secrets

DEFAULTS = {"enabled": False, "top": 10, "taxi_min_rides": 3, "clean_min_km": 25}
KIND = "page_set"
ID_RE = re.compile(r"^[0-9a-f]{10}\Z")
_CAR_RE = re.compile(r"^[a-z0-9_]{1,60}\Z")
_DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}")
LAPS, BADGES, HIGHLIGHTS, GARAGE, LISTED = 8, 12, 8, 60, 300
TIERS = ("bronze", "silver", "gold")
HIGH_KINDS = ("record", "win", "medal", "badge", "chapter", "map")


def _int(v, default=0):
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) < 1e15 else default


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) < 1e15 else 0.0


def rules(c):
    """The "showcase" block over the defaults; a wrong value gives the default."""
    b = c.get("showcase") if isinstance(c, dict) and isinstance(c.get("showcase"), dict) else {}
    out = {"enabled": b.get("enabled") is True}
    for k, lo, hi in (("top", 1, 25), ("taxi_min_rides", 1, 100), ("clean_min_km", 1, 1000)):
        v = b.get(k)
        out[k] = v if isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi else DEFAULTS[k]
    return out


# ------------------------------------------------------------------------------------------------ the action (both)
def shape(p):
    """The payload of page_set (evo_actions.validate): {on, clean, garage, car}. ValueError when it is not one."""
    p = p if isinstance(p, dict) else {}
    out = {}
    for k, default in (("on", None), ("clean", False), ("garage", True)):
        v = p.get(k, default)
        if not isinstance(v, bool):
            raise ValueError("your page is on or off")
        out[k] = v
    car = p.get("car") or ""
    if not isinstance(car, str) or (car and not _CAR_RE.match(car)):
        raise ValueError("pick a car")
    out["car"] = car
    return out


# ------------------------------------------------------------------------------------------------ the engine
def _set_ok(e):
    return (isinstance(e, dict) and e.get("type") == KIND and isinstance(e.get("sid"), str) and isinstance(e.get("ts"), str)
            and isinstance(e.get("on"), bool) and isinstance(e.get("page"), str) and bool(ID_RE.match(e["page"])))


def state(entries, week_of_t, clean_piece):
    """For compute(): {"sets": {sid: its last page_set}, "km": {sid: {total, weeks, cars}} of the drivers whose page is
    on}. week_of_t(epoch) = the Monday of its local week; clean_piece = evo_cars.clean_piece, None without the car link."""
    sets = {}
    for e in sorted((e for e in entries if _set_ok(e)), key=lambda e: (e["ts"], _int(e.get("seq")))):
        sets[e["sid"]] = {"on": e["on"], "id": e["page"], "clean": e.get("clean") is True,
                          "garage": e.get("garage") is not False, "car": str(e.get("car") or "")}
    on = {sid for sid, s in sets.items() if s["on"]}
    rows, seen = {}, set()
    for e in entries if on and clean_piece is not None else ():
        if not isinstance(e, dict) or e.get("type") != "car_use" or e.get("sid") not in on or e.get("sig") in seen:
            continue
        seen.add(e.get("sig"))
        for x in e["pieces"][:6] if isinstance(e.get("pieces"), list) else ():
            q = clean_piece(x)
            if q is not None and q.get("km"):
                rows.setdefault(e["sid"], []).append((q["from"], q["to"], q["km"], q["car"]))
    km, weeks = {}, {}                  # weeks: one date sum per quarter of an hour, not one per piece
    for sid, lst in rows.items():
        k = km[sid] = {"total": 0.0, "weeks": {}, "cars": {}}
        end = 0
        for f, to, n, car in sorted(lst):
            if f < end - 5:                 # the same minutes sent twice count once
                continue
            end, w = to, weeks.get(to // 900)
            if w is None:
                w = weeks[to // 900] = week_of_t(to)
            k["total"] += n
            k["weeks"][w] = k["weeks"].get(w, 0.0) + n
            k["cars"][car] = k["cars"].get(car, 0.0) + n
    return {"sets": sets, "km": km}


def check(result, c, sid, p, params, base):
    """check_action for page_set -> (ledger entry, message)."""
    st = result.get("showcase")
    if not rules(c)["enabled"] or st is None:
        raise ValueError("driver pages are not open yet")
    x = shape(params)
    if x["car"] and x["car"] not in p["cars"] and x["car"] not in p["impounded"]:
        if not x["on"]:                 # going private never fails on a car that was sold meanwhile
            x["car"] = ""
        else:
            raise ValueError("pick a car from your own garage")
    old = st["sets"].get(sid)
    if old and all(old[k] == x[k] for k in x) or not old and not x["on"]:
        raise ValueError("nothing changed")
    pid, used = old["id"] if old else "", {s["id"] for s in st["sets"].values()}
    while not pid or (not old and pid in used):
        pid = secrets.token_hex(5)
    return dict(base, type=KIND, page=pid, **x), ("your page is public" if x["on"] else "your page is private")


def me(result, sid):
    """The own page's "showcase" block; the link id is there from the first time on."""
    s = result["showcase"]["sets"].get(sid)
    return dict(s) if s else {"on": False, "id": "", "clean": False, "garage": True, "car": ""}


def _km(st, sid, p, week=None):
    k, rp = st["km"].get(sid) or {}, p.get("rp") or {}
    wk = rp.get("week") or {}
    if week is None:
        return max(_num(k.get("total")), sum(_num(w[2]) for w in wk.values()))
    return max(_num((k.get("weeks") or {}).get(week)), _num((wk.get(week) or [0, 0, 0.0])[2]))


def _stars(p, week=None, week_of=None):
    """The stars of the rated taxi rides: of one week, else the last 20 (the rating the career uses)."""
    st = [_int(j.get("stars")) for j in ((p.get("rp") or {}).get("jobs") or {}).values()
          if j.get("kind") == "taxi" and _int(j.get("stars")) > 0
          and (week is None or week_of(str(j.get("at") or "")[:10]) == week)]
    return st if week is not None else st[-20:]


def _was_clean(p, t0, t1):
    rp = p.get("rp") or {}
    if any(t0 <= _num(f.get("t")) < t1 for f in rp.get("fines") or ()) or any(t0 <= _num(t) < t1 for t in rp.get("busted") or ()):
        return False
    return not any(_num(s[1]) < t1 and (s[2] is None or _num(s[2]) > t0) for s in p.get("fake_spans") or ())


def _highlights(p, ach_names, police, ch_names, routes):
    """The newest things worth showing, from facts the career board shows too: [{k, what, route, at}]."""
    out = []
    for r in p["history"]:
        what = str(r.get("what") or "")
        if r.get("route") in ("Bet", "Crew", "Back", "Police", "Fines"):
            continue
        if "route record" in what.split(" + "):
            out.append(("record", "", r["route"], r["at"]))
        m = re.match(r"won a race against (\d+) driver", what)
        if m:
            out.append(("win", m.group(1), r["route"], r["at"]))
    for rk, m in p["medals"].items():
        t = TIERS[max(1, min(3, _int(m.get("tier"), 1))) - 1]
        if m.get(t):
            out.append(("medal", t, routes.get(rk, ""), m[t]))
    out += [("badge", ach_names[i], "", at) for i, at in p["ach"].items() if i in ach_names and i not in police]
    out += [("chapter", ch_names[i], "", at) for i, at in p["chapters"].items() if i in ch_names]
    out += [("map", str(t.get("title") or ""), f'{_num(t.get("pct")):g}', t.get("at"))
            for t in ((p.get("rp") or {}).get("tiers") or {}).values()]
    out.sort(key=lambda x: str(x[3]), reverse=True)
    return [{"k": k, "what": w, "route": r, "at": str(at)[:10]} for k, w, r, at in out[:HIGHLIGHTS]]


def pages(result, c, E):
    """evo_private.json "showcase": {"v", "pages": {id: page}, "week", "last"}: only drivers whose page is on.
    E = the engine's helpers: week_of(day), week_add(week, n), week_label(week), epoch(ts), police (badge ids never
    shown), shop (the dealer), crews2 (crews 2.0 is on: crews have a page), crew_v2(crew) (its public row or {}),
    crew_jobs(week, members), rp ({sid: public roleplay card}, {} while roleplay is off)."""
    st, people, r = result["showcase"], result["people"], rules(c)
    row = {d["sid"]: (n, d) for n, d in enumerate(result["drivers"], 1)}
    on = [sid for sid, s in st["sets"].items() if s["on"] and sid in row]
    ach = {a["id"]: a["name"] for a in result.get("ach_defs") or ()}
    chn = {x["id"]: x["name"] for x in result.get("ch_defs") or ()}
    cars, week = E.shop["cars"], E.week_of(result["today"])
    boards = {rk: sorted(b.values()) for rk, b in result["best"].items()} if on else {}
    crews, out = {}, {}

    def page(sid):
        s, p, (pos, d) = st["sets"][sid], people[sid], row[sid]
        rp = E.rp.get(sid)
        pg = {"id": s["id"], "driver": p["driver"], "pos": pos, "of": len(row), "rank": d["rank"], "xp": d["xp"],
              "next_rank": d["next_rank"], "next_xp": d["next_xp"], "title": d["title"], "plate": p["plate"],
              "since": min(p["days"]) if p["days"] else "", "finishes": d["finishes"], "routes": d["routes"],
              "records": d["records"], "races": d["races"], "wins": d["wins"], "drag_wins": d["drag_wins"],
              "km": round(_km(st, sid, p)), "km_week": round(_km(st, sid, p, week), 1)}
        cr = (result.get("crews") or {}).get(p["crew"])
        if cr and not cr["closed"]:
            if cr["id"] not in crews:
                v = E.crew_v2(cr) or {}
                crews[cr["id"]] = {"id": cr["id"], "name": cr["name"], "tag": cr["tag"], "page": bool(v),
                                   "emblem": v.get("emblem"), "tier": _int(v.get("tier"))}
            pg["crew"] = crews[cr["id"]]
        by = (st["km"].get(sid) or {}).get("cars") or {}
        if (s["car"] in p["cars"] or s["car"] in p["impounded"]) and s["car"] in cars:      # impounded: see the garage
            pg["fav"] = {"name": cars[s["car"]]["name"], "km": 0}
        elif by:
            name = max(sorted(by), key=lambda n: by[n])
            pg["fav"] = {"name": name, "km": round(by[name])}
        if s["garage"]:         # an impounded car is still theirs: leaving it out would tell on them
            pg["garage"] = [{"name": cars[i]["name"], "cls": str(cars[i].get("class") or "")}
                            for i in sorted(set(p["cars"]) | set(p["impounded"]), key=lambda i: (-_int((cars.get(i) or {}).get("price")), i))
                            if i in cars][:GARAGE]
        if rp:
            stars = _stars(p)
            pg["rp"] = {"map_pct": rp["map_pct"], "map_title": rp["map_title"], "jobs": rp["jobs"],
                        "taxi": round(sum(stars) / len(stars), 1) if len(stars) >= r["taxi_min_rides"] else 0}
        got = [(at, ach[i]) for i, at in p["ach"].items() if i in ach and i not in E.police]
        pg["badges"] = {"n": len(got), "list": [{"name": n, "at": str(at)[:10]} for at, n in got[::-1][:BADGES]]}
        if "medals" in d:
            pg["medals"] = dict(d["medals"])
        laps = []
        for rk, x in p["routes"].items():
            board = boards.get(rk) or []
            laps.append({"route": x["name"], "ms": x["ms"], "pos": 1 + bisect.bisect_left(board, x["ms"]),
                         "of": len(board), "medal": _int((p["medals"].get(rk) or {}).get("tier"))})
        laps.sort(key=lambda x: (x["pos"], -x["of"], x["route"].lower()))
        pg["laps"] = laps[:LAPS]
        pg["high"] = _highlights(p, ach, E.police, chn, {k: v["name"] for k, v in p["routes"].items()})
        return pg

    for sid in list(on):
        try:
            out[st["sets"][sid]["id"]] = page(sid)
        except Exception as ex:         # noqa: BLE001 - one odd career costs one page, never everybody's
            on.remove(sid)
            print(f"career: one driver page left out: {type(ex).__name__}")
    return {"v": 1, "pages": out, "week": _week(result, st, on, r, week, E),
            "last": _week(result, st, on, r, E.week_add(week, -1), E)}


def _week(result, st, on, r, week, E):
    people, t0, t1 = result["people"], E.epoch(week + " 00:00:00"), E.epoch(E.week_add(week) + " 00:00:00")
    km, taxi, clean = [], [], []
    for sid in on:
        p, s = people[sid], st["sets"][sid]
        who, n = {"id": s["id"], "driver": p["driver"]}, round(_km(st, sid, p, week), 1)
        if n >= 1:
            km.append(dict(who, km=n))
        if s["clean"] and n >= r["clean_min_km"] and _was_clean(p, t0, t1):
            clean.append(dict(who, km=n))
        stars = _stars(p, week, E.week_of)
        if len(stars) >= r["taxi_min_rides"]:
            taxi.append(dict(who, stars=round(sum(stars) / len(stars), 2), rides=len(stars)))
    crew = []
    for cr in (result.get("crews") or {}).values():
        n = 0 if cr["closed"] or not E.rp else _int(E.crew_jobs(week, cr["members"]))
        if n:
            crew.append({"id": cr["id"] if E.crews2 else "", "name": cr["name"], "tag": cr["tag"], "jobs": n})
    for lst in (km, clean):
        lst.sort(key=lambda x: (-x["km"], x["driver"].lower()))
    taxi.sort(key=lambda x: (-x["stars"], -x["rides"], x["driver"].lower()))
    crew.sort(key=lambda x: (-x["jobs"], x["name"].lower()))
    top = r["top"]
    return {"label": E.week_label(week), "from": week, "km": km[:top], "taxi": taxi[:top], "clean": clean[:top],
            "crew": crew[:top], "taxi_min": r["taxi_min_rides"], "clean_min": r["clean_min_km"]}


# ------------------------------------------------------------------------------------------------ the website
def _s(v, n):
    """A text of at most n characters, control characters out."""
    return "".join(ch for ch in v if ch.isprintable())[:n] if isinstance(v, str) else ""


def _list(v):
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def _day(v):
    return v[:10] if isinstance(v, str) and _DAY_RE.match(v) else ""


def _pid(v):
    return v if isinstance(v, str) and ID_RE.match(v) else ""


def site_doc(private_doc):
    """The "showcase" part of evo_private.json, None while driver pages are off."""
    d = private_doc.get("showcase") if isinstance(private_doc, dict) else None
    return d if isinstance(d, dict) and isinstance(d.get("pages"), dict) else None


def site_page(doc, pid, hidden, emblem):
    """GET /api/evo-driver?id= -> the page, known keys only; None for an unknown id, a private page and a driver on
    the site's hidden list alike. hidden(name, pid) = the site's name rule; emblem(v) cleans a crew emblem."""
    p = doc["pages"].get(pid) if doc and _pid(pid) else None
    if not isinstance(p, dict) or not _s(p.get("driver"), 40) or hidden(p.get("driver"), pid):
        return None
    out = {"id": pid, "driver": _s(p["driver"], 40)}
    out.update({k: _s(p.get(k), n) for k, n in (("rank", 40), ("next_rank", 40), ("title", 40), ("plate", 8))})
    out.update({k: max(0, _int(p.get(k))) for k in ("pos", "of", "xp", "next_xp", "finishes", "routes", "records", "races",
                                                  "wins", "drag_wins", "km")})
    out.update(km_week=max(0.0, _num(p.get("km_week"))), since=_day(p.get("since")))
    cr = p.get("crew")
    if isinstance(cr, dict) and _s(cr.get("name"), 24):
        out["crew"] = {"id": _pid(cr.get("id")) if cr.get("page") is True else "", "name": _s(cr["name"], 24),
                       "tag": _s(cr.get("tag"), 4), "tier": max(0, min(5, _int(cr.get("tier")))),
                       "emblem": emblem(cr["emblem"]) if isinstance(cr.get("emblem"), dict) else None}
    if isinstance(p.get("fav"), dict) and _s(p["fav"].get("name"), 48):
        out["fav"] = {"name": _s(p["fav"]["name"], 48), "km": max(0, _int(p["fav"].get("km")))}
    if isinstance(p.get("garage"), list):
        out["garage"] = [{"name": _s(x.get("name"), 48), "cls": _s(x.get("cls"), 20)} for x in _list(p["garage"])[:GARAGE]]
    if isinstance(p.get("rp"), dict):
        x = p["rp"]
        out["rp"] = {"map_pct": max(0.0, min(100.0, _num(x.get("map_pct")))), "map_title": _s(x.get("map_title"), 40),
                     "jobs": max(0, _int(x.get("jobs"))), "taxi": max(0.0, min(5.0, _num(x.get("taxi"))))}
    b = p.get("badges") if isinstance(p.get("badges"), dict) else {}
    out["badges"] = {"n": max(0, _int(b.get("n"))),
                     "list": [{"name": _s(x.get("name"), 40), "at": _day(x.get("at"))} for x in _list(b.get("list"))[:BADGES]]}
    if isinstance(p.get("medals"), dict):
        out["medals"] = {t: max(0, _int(p["medals"].get(t))) for t in TIERS}
    out["laps"] = [{"route": _s(x.get("route"), 60), "ms": max(0, _int(x.get("ms"))), "pos": max(1, _int(x.get("pos"), 1)),
                    "of": max(1, _int(x.get("of"), 1)), "medal": max(0, min(3, _int(x.get("medal"))))}
                   for x in _list(p.get("laps"))[:LAPS]]
    out["high"] = [{"k": x["k"], "what": _s(x.get("what"), 60), "route": _s(x.get("route"), 60), "at": _day(x.get("at"))}
                   for x in _list(p.get("high"))[:HIGHLIGHTS] if x.get("k") in HIGH_KINDS]
    return out


def site_list(doc, hidden):
    """GET /api/evo-drivers -> {"week", "last", "drivers"}: both weeks' lists and the public pages (by XP)."""
    def week(w):
        w = w if isinstance(w, dict) else {}
        out = {"label": _s(w.get("label"), 12), "from": _day(w.get("from")), "taxi_min": max(1, _int(w.get("taxi_min"), 1)),
               "clean_min": max(1, _int(w.get("clean_min"), 1))}
        for k in ("km", "taxi", "clean"):
            out[k] = [{"id": x["id"], "driver": _s(x.get("driver"), 40),
                       **({"stars": _num(x.get("stars")), "rides": _int(x.get("rides"))} if k == "taxi" else
                          {"km": _num(x.get("km"))})}
                      for x in _list(w.get(k)) if _pid(x.get("id")) in doc["pages"] and _s(x.get("driver"), 40)
                      and not hidden(x["driver"], x["id"])][:25]
        out["crew"] = [{"id": _pid(x.get("id")), "name": _s(x.get("name"), 24), "tag": _s(x.get("tag"), 4),
                        "jobs": max(0, _int(x.get("jobs")))} for x in _list(w.get("crew")) if _s(x.get("name"), 24)][:25]
        return out

    who = [{"id": i, "driver": _s(p.get("driver"), 40), "rank": _s(p.get("rank"), 40), "xp": max(0, _int(p.get("xp"))),
            "tag": _s((p.get("crew") or {}).get("tag"), 4) if isinstance(p.get("crew"), dict) else ""}
           for i, p in doc["pages"].items()
           if _pid(i) and isinstance(p, dict) and _s(p.get("driver"), 40) and not hidden(p["driver"], i)]
    who.sort(key=lambda x: (-x["xp"], x["driver"].lower()))
    return {"week": week(doc.get("week")), "last": week(doc.get("last")), "drivers": who[:LISTED], "total": len(who)}


_TAGS = "<!-- driver-tags -->"
_TEXT = {
    "en": {"none": "This page is private", "none_d": "There is no public driver page here.",
           "list": "Drivers of the week - ChilledDVS EVO",
           "list_d": "Most km, best taxi rating, cleanest driver and best crew of the week on the ChilledDVS AC EVO Eifel server.",
           "crew": "Crew", "car": "Favourite car", "badges": "badges", "wins": "race wins"},
    "es": {"none": "Esta página es privada", "none_d": "Aquí no hay ninguna página pública de piloto.",
           "list": "Pilotos de la semana - ChilledDVS EVO",
           "list_d": "Más km, mejor nota de taxi, piloto más limpio y mejor banda de la semana en el servidor Eifel de "
                     "ChilledDVS en AC EVO.",
           "crew": "Banda", "car": "Coche favorito", "badges": "insignias", "wins": "carreras ganadas"}}


def site_html(text, page=None, listing=False, lang="en"):
    """evo-driver.html with its title and link-preview tags, made here because link previews run no script."""
    t = _TEXT.get(lang) or _TEXT["en"]
    path = "/evo/drivers"
    if listing:
        title, desc = t["list"], t["list_d"]
    elif page is None:
        title, desc, path = t["none"] + " - ChilledDVS EVO", t["none_d"], ""
    else:
        cr, bits = page.get("crew"), [f'{page["rank"]}, {page["xp"]:,} XP']
        title = page["driver"] + (f' - {page["title"]}' if page["title"] else "") + " - ChilledDVS EVO"
        if cr:
            bits.append(f'{t["crew"]}: ' + (f'[{cr["tag"]}] ' if cr["tag"] else "") + cr["name"])
        if page.get("fav"):
            bits.append(f'{t["car"]}: {page["fav"]["name"]}')
        if page["km"]:
            bits.append(f'{page["km"]:,} km')
        if page["badges"]["n"] > 1:
            bits.append(f'{page["badges"]["n"]} {t["badges"]}')
        if page["wins"] > 1:
            bits.append(f'{page["wins"]} {t["wins"]}')
        desc, path = " \u00b7 ".join(bits), "/evo/driver?id=" + page["id"]
    e = html.escape
    tags = [f"<title>{e(title)}</title>", f'<meta name="description" content="{e(desc)}">']
    if not listing:                         # shared by hand, not found through a search for somebody's name
        tags.append('<meta name="robots" content="noindex">')
    tags += [f'<meta property="og:{k}" content="{e(v)}">' for k, v in (
        ("type", "website" if listing or page is None else "profile"), ("site_name", "ChilledDVS"), ("title", title),
        ("description", desc), ("image", "https://chilleddvs.com/og-banner.jpg")) + (
        (("url", "https://chilleddvs.com" + path),) if path else ())]
    tags.append('<meta name="twitter:card" content="summary_large_image">')
    return text.replace(_TAGS, "\n".join(tags), 1)
