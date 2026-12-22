"""EVO missions (2026-12-22): missions everybody can do, less pay for the same route again, the clean record with its
trusted jobs, and the first camera flash of a day as a warning.

What was there already and stays as it is: the three daily contracts (evo_career, the same for everyone), the weekly
goal for the whole server ("Together", evo_challenges: shared total, live bar, 500 each), 110 badges (evo_career).
This module adds, each behind its own switch in a dated row of career_config.json:

  "missions": {"changes": [{"from": "2027-01-04", "repeat": {"on": true}, "daily": {"on": true},
                            "clean": {"on": true}, "first_flash": true}]}

  repeat       finish pay of the same route on the same day: 100, 100, 75, 50, 25 % (XP stays whole)
  daily        contract 2 becomes a job mission ("Do 3 jobs" or "Do 2 jobs without a speeding fine") and contract 3
               never needs a second player. Contract 1 stays the Route of the Day.
  clean        10 jobs without a fine open 3 trusted jobs a day (longer deliveries, better paid). A fine or a police
               stop takes 3 off the record.
  first_flash  the first camera flash of a day is a warning (instead of police2's first of a session, up to 3 a day)

THE NUMBERS (measured 22/12 on eifel_world.json, 5 days x 2 drivers, 65 km/h average, 25 s a stop, 2 km to a pickup)
  euros an hour   delivery 4,800 | day taxi 5,000 (6,250 with 5 stars) | night taxi 6,350 (7,930) | convoy 6,550
                  trusted 6,180: better than a delivery. Review 22/12, from 65 to 160 km/h with 5 stars and a full
                  shift chain: 5 to 9 % over a convoy or a day taxi, 17 % under a night taxi, still the best job
  trusted jobs    at most 3 a day, inside the 25 paid jobs. Against deliveries in the same time: about +950 a day
  daily missions  at most 250 + 400 + 500 = 1,150 a day, exactly what the contracts could pay before
  repeat          5 finishes of one route: 2,000 -> 1,400 (-600 per route per day)
  first_flash     at most 1 warning a day (police2: 3)
  No new money for the weekly goal or for the record itself.

A row counts from the local midnight of its "from" day; no row = nothing here runs and every wallet stays the same.
Never change a row that has started: add a new one. Pure: stdlib only, no files, no clock. The engine loads it with
_mod62; the app imports it for the job board and the Missions page.
"""
import copy
import datetime
import re

DEFAULTS = {
    "repeat": {"on": False, "pct": [100, 100, 75, 50, 25]},
    "daily": {"on": False, "jobs": 3, "jobs_money": 400, "clean_jobs": 2, "clean_money": 400, "xp": 15},
    "clean": {"on": False, "need": 10, "minus": 3, "per_day": 3, "per_km": 110, "per_drop": 70, "drops": [2, 3],
              "leg_km": [1.5, 5.0]},
    "first_flash": False,
}
BOUNDS = {"daily": {"jobs": (1, 10), "jobs_money": (0, 500), "clean_jobs": (1, 10), "clean_money": (0, 500),
                    "xp": (0, 20)},
          "clean": {"need": (1, 100), "minus": (0, 100), "per_day": (0, 5), "per_km": (0, 130), "per_drop": (0, 100)}}
TYPES = ("jobs_day", "jobs_clean")
SLOTS = [["finish_route"], ["jobs_day", "jobs_clean"], ["beat_time", "routes_count"]]
KEY_SUFFIX = "|trusted"                 # the trusted board is evo_rp's own board of this key
FINE_SLACK_S = 30                       # a fine this close to a job belongs to it
GRACE_S = 600                           # a trusted job open at its start stays payable (the app's data is minutes old)
LOG_KEEP = 40
_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _int(v, default=0):
    try:
        return default if isinstance(v, bool) else int(v)
    except (TypeError, ValueError, OverflowError):
        return default


def _pair(v, lo, hi, kind):
    """[a, b] with lo <= a <= b <= hi, else None."""
    if not isinstance(v, (list, tuple)) or len(v) != 2 or any(isinstance(x, bool) or not isinstance(x, (int, float)) for x in v):
        return None
    return [kind(v[0]), kind(v[1])] if lo <= v[0] <= v[1] <= hi else None      # a NaN fails here, before int()


# ------------------------------------------------------------------------------------------------ rules
def _real_day(v):
    try:
        return isinstance(v, str) and bool(_DAY.match(v)) and bool(datetime.date.fromisoformat(v))
    except ValueError:                  # 2026-13-45
        return False


def rows(c):
    """The valid dated rows, oldest first. A row without a real day in "from" is no row."""
    blk = c.get("missions") if isinstance(c, dict) else None
    lst = blk.get("changes") if isinstance(blk, dict) else None
    out = [(x["from"], i, x) for i, x in enumerate(lst if isinstance(lst, list) else [])
           if isinstance(x, dict) and _real_day(x.get("from"))]
    return [x for _f, _i, x in sorted(out, key=lambda r: r[:2])]


def at(c, day):
    """The merged, bounded rules of one local day; None before the first row."""
    use = [x for x in rows(c) if x["from"] <= str(day)]
    if not use:
        return None
    r = copy.deepcopy(DEFAULTS)
    for x in use:
        if isinstance(x.get("first_flash"), bool):
            r["first_flash"] = x["first_flash"]
        for blk in ("repeat", "daily", "clean"):
            v = x.get(blk)
            if not isinstance(v, dict):
                continue
            if isinstance(v.get("on"), bool):
                r[blk]["on"] = v["on"]
            for k, (lo, hi) in BOUNDS.get(blk, {}).items():
                if k in v:
                    r[blk][k] = max(lo, min(hi, _int(v[k], DEFAULTS[blk][k])))
        p = x["repeat"].get("pct") if isinstance(x.get("repeat"), dict) else None
        if isinstance(p, list) and p:       # never more than full pay
            r["repeat"]["pct"] = [max(0, min(100, _int(n, 100))) for n in p[:20]]
        cl = x["clean"] if isinstance(x.get("clean"), dict) else {}
        r["clean"]["drops"] = _pair(cl.get("drops"), 1, 3, int) or r["clean"]["drops"]
        r["clean"]["leg_km"] = _pair(cl.get("leg_km"), 0.5, 8.0, float) or r["clean"]["leg_km"]
    return r


def public(r):
    """What the guide and the pages may know (no answer while every part is off)."""
    if not r or not (r["repeat"]["on"] or r["daily"]["on"] or r["clean"]["on"] or r["first_flash"]):
        return None
    return {"repeat": list(r["repeat"]["pct"]) if r["repeat"]["on"] else [], "daily": r["daily"]["on"],
            "clean": {k: r["clean"][k] for k in ("need", "minus", "per_day")} if r["clean"]["on"] else None,
            "first_flash": r["first_flash"]}


def config_rows(old_c, new_c):
    """--check-config: what changes here."""
    a, b = rows(old_c), rows(new_c)
    out = [f"missions: new row from {x['from']}" for x in b if x not in a]
    out += [f"missions: row from {x['from']} is gone or edited   <- past pay changes if that day has passed"
            for x in a if x not in b]
    blk = new_c.get("missions") if isinstance(new_c, dict) else None
    n = len(blk["changes"]) if isinstance(blk, dict) and isinstance(blk.get("changes"), list) else 0
    if n > len(b):
        out.append(f"check: missions: {n - len(b)} row(s) without a valid from (YYYY-MM-DD) are ignored")
    if b and b != a:
        r = at(new_c, b[-1]["from"])
        same = {"repeat": ("pct",), "daily": ("jobs", "jobs_money", "clean_jobs", "clean_money", "xp"),
                "clean": ("need", "minus", "per_day")}
        for part, keys in same.items():
            if r[part]["on"] and any(r[part][k] != DEFAULTS[part][k] for k in keys):
                out.append(f"check: missions.{part}: evo-guide.html has the default numbers in its text, change it too")
    return out


# ------------------------------------------------------------------------------------------------ repeat
def _nth(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def repeat_pct(r, n):
    """The pay % of the n-th paid finish (1 = first) of one route on one day."""
    if not r or not r["repeat"]["on"]:
        return 100
    p = r["repeat"]["pct"]
    return p[min(max(1, n), len(p)) - 1]


def finish_text(pct, n):
    """The finish's words in the pay history: it says why it is less."""
    return "finish" if pct >= 100 else f"finish ({pct}% pay: {_nth(n)} time here today)"


# ------------------------------------------------------------------------------------------------ daily missions
def daily_rules(r, cc, jobs_on):
    """The contracts block of a day with the job missions in; unchanged while off or without jobs."""
    if not r or not r["daily"]["on"] or not jobs_on:
        return cc
    d = r["daily"]
    out = dict(cc, slots=[list(s) for s in SLOTS],        # no race or drag type: not even as the fallback
               types={k: v for k, v in (cc.get("types") or {}).items() if k not in ("race_win", "drag_win")})
    out["types"]["jobs_day"] = {"name": "Do 1 job" if d["jobs"] == 1 else "Do {count} jobs", "tag": "Jobs",
                                "money": d["jobs_money"], "xp": d["xp"], "weight": 1, "count": d["jobs"]}
    out["types"]["jobs_clean"] = {"name": "Do 1 job without a speeding fine" if d["clean_jobs"] == 1 else
                                  "Do {count} jobs without a speeding fine", "tag": "Clean",
                                  "money": d["clean_money"], "xp": d["xp"], "weight": 1, "count": d["clean_jobs"]}
    return out


# ------------------------------------------------------------------------------------------------ clean record
def clean_state():
    return {"n": 0, "jobs": 0, "log": [], "fined": []}


def _log(st, t):
    st["log"].append([float(t), st["n"]])
    del st["log"][:-LOG_KEEP]


def clean_fine(st, r, t):
    """A fine or a police stop at t."""
    st["fined"].append(float(t))
    del st["fined"][:-LOG_KEEP]
    if r and r["clean"]["on"]:
        st["n"] = max(0, st["n"] - r["clean"]["minus"])
        _log(st, t)


def clean_job(st, r, t0, t1):
    """A paid job driven from t0 to t1 -> was it without a fine?"""
    if any(t0 - FINE_SLACK_S <= f <= t1 + FINE_SLACK_S for f in st["fined"]):
        return False
    if r and r["clean"]["on"]:
        st["n"] = min(r["clean"]["need"], st["n"] + 1)
        st["jobs"] += 1
        _log(st, t1)
    return True


def open_at(st, r, t):
    """Were the trusted jobs open for this driver at t (or in the GRACE_S before it)?"""
    if not r or not r["clean"]["on"]:
        return False
    vals = [0]
    for lt, n in (st or {}).get("log") or ():
        if lt <= t - GRACE_S:
            vals = [n]                  # the last one before the window
        elif lt <= t + 60:
            vals.append(n)
    return max(vals) >= r["clean"]["need"]


def flash_take(days, day):
    """days = the driver's warned days. True = this is the day's first flash: a warning."""
    if day in days:
        return False
    days.append(day)
    del days[:-14]
    return True


# ------------------------------------------------------------------------------------------------ trusted jobs
def trusted_block(r):
    """What the app needs to make the same board: it travels inside the roleplay rules as "trusted"."""
    if not r or not r["clean"]["on"] or r["clean"]["per_day"] < 1:
        return None
    return {k: copy.deepcopy(r["clean"][k]) for k in ("need", "minus", "per_day", "per_km", "per_drop", "drops", "leg_km")}


def trusted_rules(R, rules, day, tr):
    """evo_rp's rules of `day` turned into the trusted board's: a few longer deliveries, nothing else."""
    base = R.rules(rules, day)
    t = R.Rules(copy.deepcopy(dict(base)))
    t.raw, t.day = base.raw, day
    for k in ("trusted", "newjobs"):
        t.pop(k, None)
    j = t["jobs"]
    j["per_day"] = {"delivery": max(0, min(5, _int(tr.get("per_day")))), "taxi_day": 0, "taxi_night": 0, "convoy": 0}
    j["drops"] = list(tr["drops"])
    j["leg_km"]["delivery"] = list(tr["leg_km"])
    j["delivery"].update(per_km=tr["per_km"], per_drop=tr["per_drop"])
    return t


def _mark(job):
    return dict(job, trusted=True)


def trusted_jobs(R, world, rules, day, driver_key, tr=None, routes=True):
    """Today's trusted jobs of one driver, open or not. Never raises: a bad block must not take the board down."""
    try:
        tr = tr or rules.get("trusted")
        if not isinstance(tr, dict):
            return []
        js = R.make_jobs(world, trusted_rules(R, rules, day, tr), day, str(driver_key or "") + KEY_SUFFIX, routes)
        return [_mark(j) for j in js if j.get("kind") == "delivery"]
    except Exception:                   # noqa: BLE001
        return []


def trusted_by_id(R, world, rules, tr, job_id, driver_key):
    """The career's check: (job, its rules), or (None, None) when it is not this driver's trusted job."""
    p = R.parse_job_id(job_id)
    if not p or not tr or p["kind"] != "delivery":
        return None, None
    t = trusted_rules(R, rules, p["day"], tr)
    job = R.job_by_id(world, t, job_id, str(driver_key or "") + KEY_SUFFIX)
    return (_mark(job), t) if job else (None, None)


def trusted_today(jobs, day):
    """Trusted jobs done from the board of `day`. The board's day, not the claim's: yesterday's job finished after
    midnight must not take one of today's three."""
    return sum(1 for j in jobs.values() if j.get("trusted") and j.get("day") == day)


def card(st, r, jobs, day):
    """The driver's own block: the record and today's trusted jobs. None while off."""
    if not r or not r["clean"]["on"]:
        return None
    st, cl = st or clean_state(), r["clean"]
    n = min(cl["need"], st["n"])
    return {"n": n, "need": cl["need"], "minus": cl["minus"], "open": n >= cl["need"], "total": st["jobs"],
            "trusted_today": trusted_today(jobs, day), "trusted_per_day": cl["per_day"]}


# ------------------------------------------------------------------------------------------------ the app
def app_card(mine):
    """The clean block of the career's answer, bounded; {} while off."""
    v = mine.get("clean") if isinstance(mine, dict) else None
    if not isinstance(v, dict) or not 1 <= _int(v.get("need")) <= 100:
        return {}
    need = _int(v.get("need"))
    n = max(0, min(need, _int(v.get("n"))))
    return {"n": n, "need": need, "minus": max(0, min(100, _int(v.get("minus")))), "open": n >= need}


def lock_text(cd):
    """"" = open; else what opens the trusted jobs."""
    if not cd:
        return "Do jobs without a speeding fine to open these"
    left = cd["need"] - cd["n"]
    return "" if left <= 0 else ("1 more job without a speeding fine opens these" if left == 1 else
                                 f"{left} more jobs without a speeding fine open these")


def refuse_text(cd):
    """The career's answer to a trusted job driven while they were locked."""
    why = lock_text(cd)
    return "trusted jobs are locked: " + why.replace("these", "them") if why else \
        "trusted jobs were still locked when you started this one"


def record_text(cd):
    return f"Clean record {cd['n']}/{cd['need']} \u00b7 a fine takes {cd['minus']} off" if cd else ""


def _left(s):
    m = max(0, _int(s)) // 60
    return f"{m // 60} h {m % 60} min" if m >= 60 else f"{m} min"


def _items(d, key):
    v = d.get(key)
    v = v.get("items") if isinstance(v, dict) else None
    return [i for i in v if isinstance(i, dict)] if isinstance(v, list) else []


def draw(ui, d, together, cd, x, y, w, money):
    """The Missions tab of F7 > Challenges: today's three, the server's goal, the week, the clean record.
    money(n) -> text. Two columns, 500 px high, nothing to click."""
    P, p = ui.pal, ui.paint
    lw = (w - 16) // 2
    rx, rw = x + lw + 16, w - lw - 16

    def bar_row(cx, cy, cw, h, title, prog, goal, done, pay):
        ui.card(cx, cy, cw, h)
        p.text(cx + 16, cy + 10, title, ui.TEXT, 14, P["muted"] if done else P["fg"], maxw=cw - 32, bold=True)
        p.bar(cx + 16, cy + h - 34, cw - 32, 7, min(1.0, (prog or 0) / max(1, goal)), P["money"] if done else None)
        p.text(cx + 16, cy + h - 22, "done" if done else f"{prog:,}/{goal:,}" if prog is not None else "", ui.HEAD, 12,
               P["money"] if done else P["muted"])
        if pay:
            p.text(cx + cw - 16, cy + h - 22, pay, ui.HEAD, 12, P["money"], anchor="ne")

    k = d.get("contracts") if isinstance(d.get("contracts"), dict) else {}
    ui.colhead(x, y, lw, "Today", f"new in {_left(k['left'])}" if k.get("left") else "the same for everyone")
    cy = y + 32
    rows3 = _items(d, "contracts")[:3]
    for i in rows3:
        bar_row(x, cy, lw, 78, str(i.get("title") or "Mission")[:70], i.get("progress"), max(1, _int(i.get("goal"), 1)),
                i.get("done") is True, f"{money(_int(i.get('money')))} \u00b7 {_int(i.get('xp'))} XP")
        cy += 86
    if not rows3:
        p.text(x, cy + 6, "No missions today.", ui.TEXT, 13, P["muted"])
    if cd:
        cy = y + 32 + 3 * 86 + 10
        ui.colhead(x, cy, lw, "Clean record")
        ui.card(x, cy + 32, lw, 104)
        p.text(x + 16, cy + 42, "Trusted jobs are open: F7 > Drive > Jobs" if cd["open"] else
               lock_text(cd).replace("these", "trusted jobs"), ui.TEXT, 14, P["fg"], maxw=lw - 32, bold=True)
        p.text(x + 16, cy + 66, "They pay more than normal deliveries.", ui.TEXT, 12.5, P["muted"], maxw=lw - 32)
        p.bar(x + 16, cy + 94, lw - 32, 7, cd["n"] / cd["need"], P["money"] if cd["open"] else None)
        p.text(x + 16, cy + 108, record_text(cd), ui.TEXT, 12, P["muted"], maxw=lw - 32)
    ui.colhead(rx, y, rw, "All drivers together", "this week")
    ry = y + 32
    tg = together if isinstance(together, dict) and together.get("target") else None
    if tg:
        bar_row(rx, ry, rw, 78, tg.get("title") or "This week", tg["total"], tg["target"], tg["total"] >= tg["target"], "")
        ok = tg["min"] > 0 and tg["mine"] >= tg["min"]
        p.text(rx, ry + 88, "Your part is done and paid." if tg.get("paid") else "Your part is done. Now fill the bar together." if ok else
               f"Your part: {tg['mine']}/{tg['min']}. Do it to share in the prize.", ui.TEXT, 12.5,
               P["money"] if ok else P["muted"], maxw=rw)
        ry += 116
    else:
        p.text(rx, ry + 6, "No goal for everyone this week.", ui.TEXT, 13, P["muted"])
        ry += 36
    wk = _items(d, "weekly")[:3]
    if wk:
        ui.colhead(rx, ry, rw, "Your week")
        ry += 32
        for i in wk:
            bar_row(rx, ry, rw, 78, str(i.get("title") or "")[:70], i.get("progress"), max(1, _int(i.get("goal"), 1)),
                    i.get("done") is True, money(_int(i.get("money"))))
            ry += 86


ES = {
    "Missions": "Misiones",
    "Mission": "Misión",
    "Trusted": "De confianza",
    "trusted": "de confianza",
    "trusted job": "trabajo de confianza",
    "Locked": "Bloqueado",
    "Do 1 job": "Haz 1 trabajo",
    "Do {0} jobs": "Haz {0} trabajos",
    "Do 1 job without a speeding fine": "Haz 1 trabajo sin multa de velocidad",
    "Do {0} jobs without a speeding fine": "Haz {0} trabajos sin multa de velocidad",
    "the same for everyone": "las mismas para todos",
    "No missions today.": "Hoy no hay misiones.",
    "Clean record": "Historial limpio",
    "Clean record {0}/{1} \u00b7 a fine takes {2} off": "Historial limpio {0}/{1} \u00b7 una multa quita {2}",
    "Trusted jobs are open: F7 > Drive > Jobs": "Trabajos de confianza abiertos: F7 > Conducir > Trabajos",
    "They pay more than normal deliveries.": "Pagan más que los repartos normales.",
    "Do jobs without a speeding fine to open these": "Haz trabajos sin multa de velocidad para abrirlos",
    "Do jobs without a speeding fine to open trusted jobs": "Haz trabajos sin multa para abrir los de confianza",
    "1 more job without a speeding fine opens these": "1 trabajo más sin multa y se abren",
    "{0} more jobs without a speeding fine open these": "{0} trabajos más sin multa y se abren",
    "1 more job without a speeding fine opens trusted jobs": "1 trabajo más sin multa abre los de confianza",
    "{0} more jobs without a speeding fine open trusted jobs": "{0} trabajos más sin multa abren los de confianza",
    "All drivers together": "Todos los pilotos juntos",
    "this week": "esta semana",
    "Your week": "Tu semana",
    "No goal for everyone this week.": "Esta semana no hay objetivo común.",
    "Your part is done and paid.": "Tu parte está hecha y cobrada.",
    "Your part is done. Now fill the bar together.": "Tu parte está hecha. Ahora llenad la barra juntos.",
    "Your part: {0}/{1}. Do it to share in the prize.": "Tu parte: {0}/{1}. Hazla para llevarte el premio.",
    "finish ({0}% pay: {1} time here today)": "meta ({0}% de pago: {1} vez aquí hoy)",
    "finish ({0}% pay: {1} time here today) + personal best": "meta ({0}% de pago: {1} vez aquí hoy) + mejor marca",
    "finish ({0}% pay: {1} time here today) + route record": "meta ({0}% de pago: {1} vez aquí hoy) + récord de la ruta",
    "finish ({0}% pay: {1} time here today) + personal best + route record":
        "meta ({0}% de pago: {1} vez aquí hoy) + mejor marca + récord de la ruta",
    "trusted jobs are locked: 1 more job without a speeding fine opens them":
        "trabajos de confianza bloqueados: 1 trabajo más sin multa y se abren",
    "trusted jobs are locked: {0} more jobs without a speeding fine open them":
        "trabajos de confianza bloqueados: {0} trabajos más sin multa y se abren",
    "trusted jobs were still locked when you started this one":
        "los trabajos de confianza aún estaban bloqueados cuando empezaste este",
    "no more trusted jobs today: new ones tomorrow": "no hay más trabajos de confianza hoy: mañana hay nuevos",
    "3rd": "3.ª", "4th": "4.ª", "5th": "5.ª",
    "Warning, no fine (first flash today).": "Aviso, sin multa (primer flash de hoy).",
}


def register_es(i18n):
    """Hand the Spanish to the app's evo_i18n (its add() came with 6.4; without it the texts stay English)."""
    add = getattr(i18n, "add", None)
    if callable(add):
        add(ES)
