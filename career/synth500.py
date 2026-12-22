"""Made-up career play for load and parity tests (test tooling only, never deployed).

config_on(raw)            the repo config with every part of the career switched on from the first made-up day
play(drivers, days, ...)  -> [(arrival epoch, "journal" | "ledger", entry)], oldest arrival first: what the board and
                          the relay would have appended, in that order. Journal lines carry their real start / finish
                          time, so an event's line arrives after its "ts", some hours late, as on the live server.
Names and Steam IDs are made up. The same arguments always give the same play."""
import copy
import datetime
import json
import os
import random
import time

HERE = os.path.dirname(os.path.abspath(__file__))
FIRST = "2026-11-20"
FROM = FIRST + " 00:00:00"
KINDS = ("TIMEATTACK", "RACE", "SPRINT")
KM = [c for c in "abcdefghjkmnpqrstuvwxyz"]


def epoch(ts):
    return datetime.datetime.strptime(ts, "%Y-%m-%d %H:%M:%S").timestamp()


def stamp(t):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t))


def sid_of(i):
    return "7656119" + "%010d" % (9000000000 + i)


def config_on(raw=None):
    """The repo's config, every switch on from FROM (roleplay, cars, police, crews 2.0, challenges, progression)."""
    if raw is None:
        with open(os.path.join(HERE, "career_config.json"), encoding="utf-8") as f:
            raw = json.load(f)
    c = copy.deepcopy(raw)
    for k in ("contracts", "weekly", "sponsors", "medals"):
        if isinstance(c.get(k), dict) and c[k].get("start"):
            c[k]["start"] = FIRST
    c["roleplay"] = {"enabled": True, "jobs": {"enabled": True}, "cameras": {"enabled": True}, "licence": {"enabled": True},
                     "fuel": {"enabled": True}, "police": {"enabled": True}, "map": {"enabled": True}}
    c["rent"] = {"enabled": True, "start": FROM, "pct": 1}
    c["progress"] = {"enabled": True, "realism": True, "start": FROM,
                     "changes": [{"from": FROM, "gates": {"licence_locks": False}},
                                 {"from": FROM, "scenes": True, "profile": True, "xp_sources": True, "loyalty_union": True}]}
    c["challenges"] = {"enabled": True, "start": FROM, "salt": "0123456789abcdef0123456789abcdef", "changes": [
        {"from": FROM, "generated": True, "community": True, "emergent": True, "player": True, "events": True}]}
    c["shared"] = {"established": {"days": 3, "km_day": 5}, "pair_days": 30, "pair_weights": [1, 0.5, 0.25], "changes": []}
    c["police2"] = {"changes": [{"from": FROM, "warning": True, "plates": True}]}
    c.setdefault("crews", {})["v2"] = {"changes": [{"from": FROM, "enabled": True, "profile": True, "roles": True,
                                                    "activities": True, "rep": True}], "mod": {}}
    return c


def _shop():
    """[(car id, car name)] and [title ids] of the engine's own dealer (names only)."""
    import evo_career as E
    with open(os.path.join(HERE, "career_config.json"), encoding="utf-8") as f:
        sh = E.shop(E.merged_config(json.load(f)))
    with open(os.path.join(HERE, "eifel_cells.json"), encoding="utf-8") as f:
        cells = json.load(f)
    return [(k, v["name"]) for k, v in sorted(sh["cars"].items())], sorted(sh["titles"]), sorted(cells)


def play(drivers=500, days=30, seed=1, active=0.65, chaos=0.01, late=0.01, first=FIRST, clicks=1.0):
    """See the module docstring. active: the chance that a driver plays on a day. chaos: damaged, doubled and
    unknown lines per line. late: journal lines that arrive up to 20 h later. clicks: money actions per session."""
    rnd = random.Random(seed)
    cars, titles, cells = _shop()
    by_id = dict(cars)
    routes = [(KINDS[i % 3], str(9_000_000_000 + i * 7919)) for i in range(40)]
    d0 = datetime.date.fromisoformat(first)
    out, seq = [], [0]
    people = [{"sid": sid_of(i), "name": "Driver %s%03d" % (KM[i % len(KM)].upper(), i), "skill": rnd.uniform(0.9, 1.4),
               "cells": rnd.sample(cells, min(len(cells), rnd.randint(200, 3000))), "cars": set(), "crew": "", "bets": [],
               "best": {}} for i in range(drivers)]
    crews, chs, open_bets, vjobs = [], [], [], []

    def add(at, where, e):
        out.append((at, len(out), where, e))
        if rnd.random() < chaos:
            bad = rnd.randrange(5)
            if bad == 0:
                out.append((at + 1, len(out), where, dict(e)))                          # the same line twice
            elif bad == 1:
                out.append((at + 1, len(out), where, {k: v for k, v in e.items() if k != "sid"}))
            elif bad == 2:
                out.append((at + 1, len(out), where, dict(e, sig=str(e.get("sig")) + "x", ts=None)))
            elif bad == 3:
                out.append((at + 1, len(out), where, {"sig": "u|%d" % len(out), "ts": e["ts"], "type": "from_the_future",
                                                      "sid": e.get("sid")}))
            else:
                out.append((at + 1, len(out), where, dict(e, sig=str(e.get("sig")) + "y", seq="x")))

    def act(t, p, typ, **kw):
        seq[0] += 1
        ts = stamp(t)
        add(t, "ledger", dict({"sig": f'web|{typ}|{p["sid"]}|{ts}|{seq[0]}', "ts": ts, "seq": int(t * 1000) * 1000 + seq[0] % 1000,
                               "sid": p["sid"], "t": round(t, 3), "type": typ}, **kw))

    def journal(t, e, arrive):
        if rnd.random() < late:
            arrive += rnd.uniform(600, 72000)
        e["seen"] = stamp(arrive)
        add(arrive, "journal", e)

    def lap(p, t, route):
        kind, aid = route
        base = 60000 + (int(aid) // 7919 % 40) * 9000
        ms = int(base * p["skill"] * rnd.uniform(0.97, 1.12))
        ts = stamp(t)
        e = {"sig": f'{ts}.{rnd.randrange(1000):03d}|{p["sid"]}|{ms}', "type": "run", "ts": ts, "kind": kind, "aid": aid,
             "sid": p["sid"], "driver": p["name"], "ms": ms}
        journal(t, e, t + rnd.uniform(5, 65))
        return ms

    def click(p, t, others):
        k = rnd.randrange(34)
        car = rnd.choice(cars)
        o = rnd.choice(people)
        rid = "%010x" % rnd.getrandbits(40)
        day = stamp(t)[:10]
        if k < 3:
            if not p["cars"]:
                act(t, p, "starter_car", car=car[0], name=car[1])
            else:
                act(t, p, "buy_car", car=car[0], name=car[1], price=rnd.choice((5000, 15000, 40000)))
            p["cars"].add(car[0])
        elif k == 3 and p["cars"]:
            cid = rnd.choice(sorted(p["cars"]))
            act(t, p, "sell_car", car=cid, name=by_id[cid], refund=2500)
            p["cars"].discard(cid)
        elif k == 4:
            tt = rnd.choice(titles)
            act(t, p, "buy_title", title=tt, name=tt.title(), price=1000)
        elif k == 5:
            act(t, p, "set_title", title=rnd.choice(titles + [""]))
        elif k == 6:
            act(t, p, "plate", text="EVO %d" % rnd.randrange(999), price=500)
        elif k < 10 and o is not p:
            act(t, p, "bet_offer", bet=rid, to=o["sid"], stake=rnd.choice((100, 500, 1000)))
            if rnd.random() < 0.8:
                act(t + rnd.uniform(5, 900), o, rnd.choice(("bet_accept",) * 4 + ("bet_decline",)), bet=rid)
            elif rnd.random() < 0.5:
                act(t + rnd.uniform(5, 900), p, "bet_cancel", bet=rid)
        elif k == 10:
            act(t, p, "sponsor_sign", sponsor=rnd.choice(("kurvenkind", "graufalke", "funkenflug", "steilhang")))
        elif k == 11 and rnd.random() < 0.2:
            act(t, p, "sponsor_quit", sponsor=rnd.choice(("kurvenkind", "graufalke", "funkenflug", "steilhang")))
        elif k < 15:
            lv, fee = rnd.choice((("club", 500), ("pro", 2000), ("elite", 5000)))
            act(t, p, "club_enter", entry=rid, level=lv, name=lv.title(), fee=fee)
            if rnd.random() < 0.2:
                act(t + 60, p, "club_leave", entry=rid)
        elif k < 17 and o is not p:
            act(t, p, "back", back=rid, to=o["sid"], stake=rnd.choice((100, 500)))
        elif k < 19 and not p["crew"]:
            if crews and (len(crews) > drivers // 12 or rnd.random() < 0.7):
                c = rnd.choice(crews)
                act(t, p, "crew_join", crew=c["id"])
                p["crew"] = c["id"]
            else:
                c = {"id": rid, "own": p}
                crews.append(c)
                p["crew"] = rid
                act(t, p, "crew_create", crew=rid, name="Team %s %d" % (rnd.choice(KM).upper(), len(crews)), tag="T%d" % (len(crews) % 999),
                    fee=2500)
                if rnd.random() < 0.5:
                    act(t + 30, p, "crew_rules", crew=rid, mode=rnd.choice(("open", "invite", "test")), gate=rnd.choice(("all", "any")),
                        reqs=rnd.sample(["stat:finishes:5", "stat:rank:300", "time:%s:%s" % routes[0], "stat:jobs:3"], 2),
                        review=rnd.random() < 0.3)
        elif k == 19 and p["crew"] and o is not p:
            act(t, p, "crew_invite", crew=p["crew"], to=o["sid"])
        elif k == 20 and p["crew"]:
            act(t, p, rnd.choice(("crew_leave", "crew_withdraw")), crew=p["crew"])
            p["crew"] = ""
        elif k == 21 and p["crew"]:
            act(t, p, "crew_kick", crew=p["crew"], to=o["sid"])
        elif k == 22 and p["crew"]:
            act(t, p, "crew_look", crew=p["crew"], shape="shield", glyph="piston", c1=1, c2=12)
            act(t, p, "crew_text", crew=p["crew"], field="desc", text="We drive most evenings")
            act(t + 1, p, "crew_role", crew=p["crew"], to=o["sid"], role="officer")
        elif k == 23:
            act(t, p, "prog_show", scenes=["ta", "jobs"], clean_public=rnd.random() < 0.5)
            act(t, p, "ch_prefs", prefs={"like": ["race"], "public": rnd.random() < 0.9, "len": "any"})
        elif k == 24:
            act(t, p, "rent_car", car=car[0], price=50, day=day, name=car[1], cls="street")
        elif k == 25 and p["cars"]:
            act(t, p, "fake_plate", car=rnd.choice(sorted(p["cars"])), on=rnd.random() < 0.7, price=1500)
        elif k == 26:
            act(t, p, "impound_release", car=car[0], fee=300)
        elif k == 27:
            act(t, p, "admin_money", money=rnd.choice((20000, 5000, -200)), note="made-up grant")
        elif k < 32:
            fmt = rnd.choice(("route", "time", "duel", "duel", "count") + (("meet", "record", "vs") if p["crew"] else ()))
            rk = "%s:%s" % rnd.choice(routes[:12])
            terms = {"route": rk, "target_ms": 60000 + rnd.randrange(12) * 10000, "count": 3, "mode": rnd.choice(("first", "best")),
                     "winners": 1, "attempts": 0}
            row = {"ch": rid, "fmt": fmt, "terms": terms, "from": round(t, 3), "to": round(t + rnd.choice((7200, 86400, 3 * 86400)), 3),
                   "prize": rnd.choice((0, 500, 1000)), "stake": 0, "scope": "all", "inv": [], "to_sid": "", "crew": "",
                   "title": "Try this"}
            if fmt == "duel":
                row.update(terms={"route": rk, "kind": "time"}, prize=0, stake=rnd.choice((0, 500)), scope="pair", to_sid=o["sid"])
                act(t + 120, o, rnd.choice(("ch_accept", "ch_accept", "ch_decline")), ch=rid, stake=row["stake"])
            elif fmt in ("meet", "record", "vs"):
                start = round(t + rnd.choice((3600, 7200)), 3)
                row.update(prize=0, crew=p["crew"], crews=[], vs="", scope="open", to=start + 3600)
                row["from"] = start
                if fmt == "meet":
                    row["terms"] = {"x": 410, "z": 2210, "r": 100, "pay": 200, "need_min": 10, "need_active": 0}
                    for g in rnd.sample(people, min(len(people), 6)):
                        act(start - 300, g, "ch_rsvp", ch=rid, going=rnd.random() < 0.9)
                        act(start + 1500, g, "ch_att", ch=rid, mins=rnd.randint(3, 20), active=0, first=start + 10, last=start + 1500,
                            wp=0, done=0, final=False)
                elif fmt == "record":
                    row["terms"] = {"route": rk}
                    row["scope"] = "crew"
                else:
                    v = rnd.choice(crews)["id"]
                    row.update(terms={"route": rk, "kind": "time", "n": 2, "points": [10, 8, 6, 5, 4, 3, 2, 1]}, scope="crews", crews=[v],
                               vs=v, stake=500)
                    act(t + 300, next(c["own"] for c in crews if c["id"] == v), "ch_accept", ch=rid, stake=500)
            else:
                chs.append(rid)
                if rnd.random() < 0.3:
                    act(t + 900, o, "ch_fund", ch=rid, amount=500)
            act(t, p, "ch_create", **row)
        elif chs:
            act(t, p, "ch_enter", ch=rnd.choice(chs[-20:]))

    for dn in range(days):
        day0 = epoch((d0 + datetime.timedelta(days=dn)).isoformat() + " 00:00:00")
        on = [p for p in people if rnd.random() < active]
        for p in on:
            t = day0 + min(86000, max(3600, rnd.gauss(19.5, 2.5) * 3600))
            end = t + rnd.uniform(1800, 7200)
            car = rnd.choice(sorted(p["cars"])) if p["cars"] and rnd.random() < 0.7 else rnd.choice(cars)[0]
            pieces, last_flush = [], t
            if rnd.random() < 0.2:
                act(t, p, "rp_cars", cars=[by_id[car]])
            while t < end:
                a, t = t, t + rnd.uniform(240, 700)
                pieces.append({"car": by_id[car] if rnd.random() < 0.97 else "Unknown Kit Car", "from": int(a), "to": int(max(a + 2, t)),
                               "mv": int((t - a) * 0.8), "id": "", "km": round((t - a) * 0.018, 2), "duty": 0, "rules": True,
                               "sq": ["3:-1"], "sil": 0, "unc": []})
                if len(pieces) >= 3 or t >= end:
                    act(t + rnd.uniform(5, 60), p, "car_use", pieces=pieces[-6:])
                    pieces = []
                    if p["cells"]:
                        n = rnd.randint(20, 80)
                        act(t, p, "rp_cells", cells=p["cells"][:n], counted=n, pct=1.0,
                            **({"tiers": [{"pct": 10, "pay": 500, "title": "Local"}]} if len(p["cells"]) % 9 == 0 else {}))
                        p["cells"] = p["cells"][n:]
                k = rnd.random()
                if k < 0.55:
                    route = rnd.choice(routes[:12] if rnd.random() < 0.7 else routes)
                    ms = lap(p, t, route)
                    b, z = t - ms / 1000 - rnd.uniform(5, 20), t + rnd.uniform(3, 30)
                    n = routes.index(route)
                    journal(b, {"sig": f'act|{p["sid"]}|{stamp(b)}|{rnd.randrange(10**6)}', "type": "activity", "ts": stamp(b),
                                "end": stamp(z), "sid": p["sid"], "driver": p["name"], "kind": route[0], "aid": route[1]}, z + 20)
                    if rnd.random() < 0.4:
                        act(z + 60, p, "rp_tp", tps=[[round(b, 1), 0.0, 0.0, round(b + 1, 1), n * 300.0 + rnd.uniform(-9, 9), 500.0],
                                                     [round(t + 1, 1), n * 300.0 + rnd.uniform(-30, 30), 2500.0, round(t + 2, 1), 0.0, 0.0]])
                elif k < 0.85:
                    kind = rnd.choice(("delivery", "delivery", "taxi", "convoy"))
                    jid = "%s|%s|%s%d" % (stamp(t)[:10], kind, p["sid"][-4:], rnd.randrange(10**6))
                    kw = {}
                    if kind == "convoy":
                        jid = "%s|convoy|%d" % (stamp(t)[:10], rnd.randrange(3))
                        kw = {"group": rnd.choice(("AAAA", "BBBB")), "convoy_bonus": 120}
                    act(t, p, "rp_job", job_id=jid, kind=kind, day=stamp(t)[:10], title="%sBread to Adenau" % ("Night fare: " if kind == "taxi" else ""),
                        secs=int(t - a), km=9.1, stars=rnd.randint(1, 5) if kind == "taxi" else None, events={}, route_km=8.4, base=600,
                        chain=rnd.randint(0, 3), pay=rnd.randint(300, 1200), note="", t_end=round(t, 3), t_start=round(a, 3), seen_km=9.0,
                        villages=["Adenau", "Herschbroich"], tb=0, **kw)
                if rnd.random() < 0.12:
                    act(t, p, "rp_fine", cam_id=str(rnd.randrange(40)), kind="fixed", speed=round(rnd.uniform(80, 160), 1), limit=70, over=20,
                        money=rnd.choice((40, 90, 180, 320)), points=rnd.randint(0, 2), wanted=rnd.randint(0, 2),
                        ref="box|%d|%d" % (seq[0], int(t - rnd.uniform(0, 30))), **({"wc": 1, "join_t": int(a)} if rnd.random() < 0.3 else {}))
                if rnd.random() < 0.1:
                    act(t, p, "rp_fuel", litres=round(rnd.uniform(5, 60), 1), at_station=True, cost=rnd.randint(10, 120), x=100, z=-200)
                if rnd.random() < 0.02:
                    act(t, p, "rp_course", fee=600, course_id="c1", secs=300, events={})
                if rnd.random() < 0.04:
                    o = rnd.choice(on)
                    if o is not p:
                        act(t, p, "rp_bust", target=o["sid"], target_name=o["name"], stars=2, fine=700, points=1, officer_pay=350)
                        if rnd.random() < 0.4:
                            act(t + 5, p, "rp_plate", target=o["sid"], car=rnd.choice(cars)[0], caught=rnd.random() < 0.5, fine=500,
                                points=1, officer_pay=200, fee=300)
                if rnd.random() < 0.05:
                    o = rnd.choice(on)
                    if o is not p:
                        ts = stamp(t)
                        add(t + 60, "ledger", {"sig": f'drag|{int(t)}|{p["name"]}|{o["name"]}', "type": "drag", "ts": ts, "sid": p["sid"],
                                               "driver": p["name"], "vs": [o["name"]], "vs_sid": [o["sid"]], "distance": 400, "margin": 0.2,
                                               "seen": stamp(t + 60)})
                if rnd.random() < 0.16 * clicks:
                    click(p, t + rnd.uniform(0, 60), on)
                t += rnd.uniform(5, 120)
        for _ in range(max(1, len(on) // 4)):                          # races of 2 to 8 drivers, now and then a guest
            t = day0 + rnd.uniform(15, 23.9) * 3600
            field = rnd.sample(on, min(len(on), rnd.randint(2, 8)))
            if len(field) < 2:
                continue
            kind, aid = rnd.choice(routes)
            start = stamp(t - rnd.uniform(120, 900))
            rows = [{"sid": p["sid"] if rnd.random() < 0.97 else None, "driver": p["name"], "pos": i + 1,
                     "status": "finished" if rnd.random() < 0.85 else "dnf"} for i, p in enumerate(field)]
            e = {"sig": f"{start}|{aid}|{rnd.randrange(10**6)}", "type": "race", "ts": stamp(t), "kind": kind, "aid": aid, "players": rows}
            if rnd.random() < 0.8:
                e["start"] = start
            journal(t, e, t + rnd.uniform(5, 65))
    out.sort(key=lambda r: r[:2])
    return [(at, where, e) for at, _n, where, e in out]


def files(rows):
    """play() -> (journal entries, ledger entries), each in arrival order."""
    return [e for _a, w, e in rows if w == "journal"], [e for _a, w, e in rows if w == "ledger"]
