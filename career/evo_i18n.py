"""Languages for the ChilledDVS EVO app (6.3, 21/12/2026): English is the source, Spanish comes from evo_i18n_es.

How it works: the app keeps writing English. Every text on its way to the screen goes through tr() (the canvas hook,
the fit and line-wrap helpers, toasts and the voice), which looks it up:
  1. the exact text (also ALL CAPS of a known text, and per line of a multi-line text);
  2. a template: "you joined {0} crews in the last 30 days" with the filled-in parts translated again;
  3. pieces joined by " · ", ": " or " - " translated one by one.
Anything not found stays English. So a missing translation never breaks a page, and English players see no change.

Numbers in a Spanish text become Spanish too (num()): "€1,250" -> "1.250 €", "2.5 km" -> "2,5 km", "21 Dec" ->
"21 dic". Lap and drag times keep their dot, as in the game.

Another module brings its own texts with add({english: spanish}) at import; "{0}" in the English makes it a template.

Setting: menu_settings.json "lang": "auto" (Windows in Spanish -> es), "en" or "es". set_lang() at start.
"""
import re

LANGS = ("auto", "en", "es")
LANG_NAMES = {"auto": "Automatic", "en": "English", "es": "Español"}
LANG = "en"

_EXACT = {}          # English text -> translation
_LOWER = {}          # english.lower() -> translation (ALL CAPS labels)
_TPL_BY_WORD = {}    # first word of the template's first literal -> [(regex, out)]
_TPL_OPEN = []       # templates that start with a placeholder
_ADDED = []          # what other modules registered with add(): kept when the table is loaded (again)
_CACHE = {}
_CACHE_MAX = 30000
_SEPS = (" \u00b7 ", " \u2192 ", ": ", " \u2014 ", " - ", " | ")
_PH = re.compile(r"\{(\d+)\}")
_WORD = re.compile(r"[A-Za-z']+")
_STOP = re.compile("([.?!][\"\u201d)]?) (?=\\S)")
_ABBR = re.compile(r"(?:^|[ (])[A-Z][a-z]{0,2}\Z")        # "St. Vith", "Dr. No": not the end of a sentence
_PIECE = re.compile(": |(?:^| )[\u00b7\u2192](?: |$)")
_THIN_MAX = 160      # "{0} in {1}" is for labels: on a long text it costs a lot of time and says nothing
_LOWWORD = re.compile(r"[a-z]{3}")
_SENTENCE = re.compile(r"[a-z] [a-z']+ [a-z]")
_NAME = re.compile(r"[A-Z0-9]\S*\Z")


def _first_word(s):
    m = _WORD.match(s)
    return m.group(0).lower() if m else ""


def problems(table):
    """Tests: what add() / load() would leave out of a {english: spanish} dict, as readable lines ([] = all fine)."""
    out = []
    for en, es, tpl in _pairs(table):
        if not (isinstance(en, str) and isinstance(es, str) and en.strip() and es.strip()):
            out.append(f"empty or not text: {en!r}")
        elif tpl and _compile(en, es) is None:
            out.append(f"placeholders do not fit: {en!r} -> {es!r}")
        elif not tpl and _PH.search(es):
            out.append(f"placeholder only in the Spanish: {en!r} -> {es!r}")
    return out


def _pairs(table):
    """(english, spanish, is a template) of a flat {en: es} dict or of {"exact": {...}, "templates": {...}}."""
    if set(table) <= {"exact", "templates"} and all(isinstance(v, dict) for v in table.values()):
        for en, es in (table.get("exact") or {}).items():
            yield en, es, False
        for en, es in (table.get("templates") or {}).items():
            yield en, es, True
    else:
        for en, es in table.items():
            yield en, es, bool(isinstance(en, str) and _PH.search(en))


def _bare(en, es):
    """The spaces and the "· " around a text stay outside: _tr() puts them back itself."""
    en, es = en.strip(), es.strip()
    if en.startswith("\u00b7 ") and es.startswith("\u00b7 "):
        en, es = en[2:].lstrip(), es[2:].lstrip()
    return en, es


def _compile(en, es):
    """A template -> (regex, spanish, placeholder of each group), or None when the placeholders do not fit."""
    en, es = _bare(en, es)
    parts = _PH.split(en)                           # literal, idx, literal, idx, ..., literal
    idx = [int(p) for p in parts[1::2]]
    if not idx or sorted(idx) != list(range(len(idx))) or set(int(i) for i in _PH.findall(es)) - set(idx):
        return None
    lits = parts[0::2]
    if not any(l.strip() for l in lits):
        return None
    used = set(int(i) for i in _PH.findall(es))
    rx = ""
    for k, l in enumerate(lits):
        rx += re.escape(l)
        if k < len(idx):
            # "{0} car{1}" with {1} not in the Spanish: only an English plural fits there ("cars", never "carrera")
            plural = idx[k] not in used and l[-1:].isalpha() and not lits[k + 1][:1].isalpha()
            rx += "(.+?)" if not plural else ("((?:e?s)?)" if l[-1].lower() in "sxzho" else "((?:s|y|ies)?)") + r"(?!\w)"
    text = "".join(lits)
    thin = sum(c.isalpha() for c in text) < 5 and not any(c.isalpha() for c in lits[0])      # "{0} in {1}"
    return re.compile(rx + r"\Z", re.S | re.I), es, idx, len(text), (en[:1], text.isupper()), thin


def _put(table, seen):
    """Texts into the lookup; the first one to bring an English text keeps it. -> how many came in."""
    n = 0
    for en, es, tpl in _pairs(table):
        if not (isinstance(en, str) and isinstance(es, str) and en and es) or en in seen:
            continue
        if tpl:
            c = _compile(en, es)
            if c is None:
                continue
            lit = _PH.split(_bare(en, es)[0])[0]
            if lit.strip():
                _TPL_BY_WORD.setdefault(_first_word(lit.lstrip()), []).append(c)
            else:
                _TPL_OPEN.append(c)
        else:
            _EXACT[en] = es
            _LOWER.setdefault(en.lower(), es)
            if en != en.strip():                     # a piece like "Do this. ": on its own it comes without the space
                _LOWER.setdefault(en.strip().lower(), es.strip())
        seen.add(en)
        n += 1
    for lst in list(_TPL_BY_WORD.values()) + [_TPL_OPEN]:
        lst.sort(key=lambda t: (-t[3], len(t[2])))    # the most specific template first
    _CACHE.clear()
    return n


_SEEN = set()        # the English texts that are in


def load(table):
    """table = {"exact": {en: es}, "templates": {en_tpl: es_tpl}} (placeholders {0}, {1}, ... in both)."""
    _EXACT.clear(); _LOWER.clear(); _TPL_BY_WORD.clear(); del _TPL_OPEN[:]; _SEEN.clear()
    _put(table, _SEEN)
    for t in _ADDED:
        _put(t, _SEEN)


def add(table):
    """A module's own Spanish: add({"Fuel": "Gasolina", "{0} km left": "Quedan {0} km"}), at import, before or after
    set_lang(). An English text that is already in keeps its Spanish, so no module changes another one's words.
    Never raises; problems(table) tells a test what would be left out. -> how many texts came in (0 = not a dict)."""
    try:
        table = {k: dict(v) if isinstance(v, dict) else v for k, v in table.items()}
        if table in _ADDED:                         # the module was imported twice
            return 0
        _ADDED.append(table)
        # before the big table is in, only remember it: that table goes first
        return _put(table, _SEEN) if _EXACT else len(list(_pairs(table)))
    except Exception:
        return 0


def set_lang(lang):
    """-> the language in effect ("en" / "es"). "auto" asks Windows."""
    global LANG
    if lang not in LANGS:
        lang = "auto"
    if lang == "auto":
        lang = windows_lang()
    if lang == "es" and not _EXACT:
        try:
            import evo_i18n_es
            load(evo_i18n_es.TABLE)
        except Exception:
            lang = "en"
    LANG = lang if lang in ("en", "es") else "en"
    _CACHE.clear()
    return LANG


def windows_lang():
    try:
        import ctypes
        lid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        return "es" if (lid & 0x3FF) == 0x0A else "en"
    except Exception:
        return "en"


def _case(src, out):
    if src.isupper() and any(c.isalpha() for c in src):
        return out.upper()
    if src[:1].isupper() and out[:1].islower():
        return out[:1].upper() + out[1:]
    return out


def _templ(s, lax=False):
    """The first template that fits. Strict (lax=False): not when a filled-in part holds a whole other piece ("... \u00b7 ...",
    a full stop) or English that has no Spanish, so a text is cut into its pieces before it comes out half and half."""
    cands = _TPL_BY_WORD.get(_first_word(s), ())
    for cre, out, order, _n, first, thin in list(cands) + _TPL_OPEN:
        if thin and len(s) > _THIN_MAX:
            continue
        m = cre.match(s)
        if not m or first[1] and s[:2] != s[:2].upper():     # "CHAPTER {0} OF {1}" is not for "Chapter 3 of 5"
            continue
        vals, bad = {}, False                         # (tr() makes the numbers of a filled-in part Spanish)
        for k, i in enumerate(order):
            v = m.group(k + 1)
            own = k == len(order) - 1 and not thin and cre.pattern.endswith(":\\ (.+?)\\Z")
            if own and tr(v) != v:                        # "Clue 1 of 3: ...": what follows the colon is a text of its own
                vals[i] = tr(v)
                continue
            if not lax and v not in _EXACT and (_PIECE.search(v) or _sentences(v) != v or thin and ", " in v):
                bad = True
                break
            vals[i] = tr(v)
            # "{0} in {1}" alone says little: with an English word left in it the text stays English
            if vals[i] == v and (thin and _LOWWORD.match(v) and not any(c.isdigit() for c in v)
                                 or (thin or not lax) and _SENTENCE.search(v)):
                bad = True
                break
        if bad:
            continue
        if s[:1].islower() != first[0].islower() and first[0].isalpha() and out[1:2].islower():
            out = (out[:1].lower() if s[:1].islower() else out[:1].upper()) + out[1:]
        try:
            return num(_PH.sub(lambda mm: vals.get(int(mm.group(1)), ""), out))
        except Exception:
            continue
    return None


def _sentences(s):
    """The text with a line end after every sentence."""
    return _STOP.sub(lambda m: m.group(0) if m.group(1) == "." and _ABBR.search(s[max(0, m.start() - 4):m.start()])
                     else m.group(1) + "\n", s)


def _pieces(s, sep, glue=None, every=False):
    """The pieces of a text on their own; None when nothing changed (every: when one piece stays English)."""
    parts = s.split(sep)
    out = [tr(p) for p in parts]
    if out == parts or every and any(a == b and not _NAME.match(a) for a, b in zip(parts, out)):
        return None
    return (sep if glue is None else glue).join(out)


def _tr(s):
    v = _EXACT.get(s)
    if v is not None:
        return v
    st = s.strip()
    if not st:
        return s
    if st != s:
        i = s.index(st[0])
        return s[:i] + tr(st) + s[i + len(st):]
    v = _LOWER.get(s.lower())
    if v is not None:
        if s[:1].islower() and v[1:2].islower():     # "meet" where the table has "Meet"
            return v[:1].lower() + v[1:]
        return _case(s, v)
    if "\n" in s:
        return "\n".join(tr(x) for x in s.split("\n"))
    for lead in ("\u00b7 ", "+ ", "- ", "\u2022 ", "> "):           # a list item: "· no race DNF"
        if s.startswith(lead) and len(s) > len(lead):
            rest = tr(s[len(lead):])
            if rest != s[len(lead):]:
                return lead + rest
    for tail in ("\u2026", "...", ".", "!", "?", ":"):
        if s.endswith(tail) and len(s) > len(tail):
            head = s[:-len(tail)]
            v = _EXACT.get(head) or _LOWER.get(head.lower())
            if v is not None:
                return _case(s, v) + tail
    if _DATE.match(s) and _DATEW.search(s) and s not in _MONTHS:      # "Jan" alone is a driver, "4 Jan" a date
        return _DATEW.sub(lambda m: _DAYS[m.group(1)], _DAYMON.sub(_daymon, s))
    v = _templ(s)
    if v is not None:
        return _case(s, v) if s.isupper() else v
    for sep in _SEPS:
        if sep in s:
            v = _pieces(s, sep)
            if v is not None:
                return v
    q = _sentences(s)                                # sentence by sentence
    if q != s:
        v = _pieces(q, "\n", " ")
        if v is not None:
            return v
    if ", " in s:
        v = _pieces(s, ", ", every=True)
        if v is not None:
            return v
    v = _templ(s, True)
    if v is not None:
        return _case(s, v) if s.isupper() else v
    return num(s)


_EUR = re.compile(r"(?<![\w.,\u20ac])([+\-\u2212]?)\u20ac(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?([kM]?)(?![\w,.]*\d)")
_RANGE = re.compile(r"\u20ac([\d,]+)\u2013([\d,]*\d)")                       # \u20ac250\u2013500 -> 250\u2013500 \u20ac
_THOU = re.compile(r"(?<![\w.,:])(\d{1,3}(?:,\d{3})+)(\.\d+)?(?![\w,]| ?\u20ac)")
_DEC = re.compile(r"(?<![\w.,:])(\d+)\.(\d{1,2})(?= ?(?:km|km/h|m|L|%|kg|pts)(?![\w]))")


_ISO = re.compile(r"(?<![\w./\\-])(\d{4})-(0\d|1[0-2])-([0-2]\d|3[01])(?![\w-]|\.\w)")     # 2026-12-20 -> 20/12/2026
_MD = re.compile(r"(?:(?<![\w./\\-])|\A)(0\d|1[0-2])-([0-2]\d|3[01])(?= \d\d:\d\d)|\A(?=\d\d-\d\d\Z)(0\d|1[0-2])-([0-2]\d|3[01])")  # 12-20 21:00 -> 20/12 21:00


def num(s):
    """Numbers and short dates the Spanish way. Safe on a text that is Spanish already. Times (4:18.4, 11.52 s) stay."""
    if not any(c.isdigit() for c in s):
        return s
    s = _RANGE.sub(lambda m: (m.group(1) + "\u2013" + m.group(2)).replace(",", ".") + " \u20ac", s)
    s = _EUR.sub(lambda m: m.group(1) + m.group(2).replace(",", ".") + (m.group(3) or "").replace(".", ",")
                 + m.group(4) + " \u20ac", s)
    s = _THOU.sub(lambda m: m.group(1).replace(",", ".") + (m.group(2) or "").replace(".", ","), s)
    s = _DEC.sub(r"\1,\2", s)
    s = _MD.sub(lambda m: (m.group(2) or m.group(4)) + "/" + (m.group(1) or m.group(3)), _ISO.sub(r"\3/\2/\1", s))
    return _DAYMON.sub(_daymon, s)


def _daymon(m):
    """21 Dec -> 21 dic, 21 December -> 21 de diciembre"""
    return m.group(1) + ("de " if len(m.group(2)) > 3 else "") + _DAYS[m.group(2)]


_DAYS = {"Mon": "lun", "Tue": "mar", "Wed": "mi\u00e9", "Thu": "jue", "Fri": "vie", "Sat": "s\u00e1b", "Sun": "dom",
         "Monday": "lunes", "Tuesday": "martes", "Wednesday": "mi\u00e9rcoles", "Thursday": "jueves", "Friday": "viernes",
         "Saturday": "s\u00e1bado", "Sunday": "domingo", "Jan": "ene", "Feb": "feb", "Mar": "mar", "Apr": "abr", "May": "may",
         "Jun": "jun", "Jul": "jul", "Aug": "ago", "Sep": "sep", "Oct": "oct", "Nov": "nov", "Dec": "dic",
         "January": "enero", "February": "febrero", "March": "marzo", "April": "abril", "June": "junio", "July": "julio",
         "August": "agosto", "September": "septiembre", "October": "octubre", "November": "noviembre",
         "December": "diciembre", "today": "hoy", "tomorrow": "ma\u00f1ana", "yesterday": "ayer", "Today": "Hoy", "Tomorrow": "Ma\u00f1ana",
         "Yesterday": "Ayer"}
_DATE = re.compile(r"(?:(?:%s)\b[ ,.]*|\d{1,4}(?::\d\d)?[ ,.]*)+\Z" % "|".join(sorted(_DAYS, key=len, reverse=True)))
_DATEW = re.compile(r"\b(%s)\b" % "|".join(sorted(_DAYS, key=len, reverse=True)))
_MONTHS = tuple(d for d in _DAYS if d[:3] in ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct",
                                              "Nov", "Dec"))
_DAYMON = re.compile(r"\b(\d{1,2} )(%s)\b" % "|".join(sorted(_MONTHS, key=len, reverse=True)))
AUDIT = None         # a set: tests record the texts that would stay English (evo_i18n.audit())


def audit(on=True):
    """Tests: keep drawing English, but record every text that Spanish would leave English."""
    global AUDIT
    if on and not _EXACT:
        import evo_i18n_es
        load(evo_i18n_es.TABLE)
    AUDIT = set() if on else None
    return AUDIT


def tr(s):
    """The text in the language in effect (English: unchanged). Never raises."""
    global LANG
    if AUDIT is not None and LANG == "en" and isinstance(s, str) and re.search("[A-Za-z]{3}", s or ""):
        LANG = "es"
        try:
            if tr(s) in (s, num(s)):
                AUDIT.add(s)
        finally:
            LANG = "en"
        return s
    if LANG == "en" or not isinstance(s, str) or not s or len(s) > 2000:
        return s
    r = _CACHE.get(s)
    if r is not None:
        return r
    try:
        r = _tr(s)
    except Exception:
        r = s
    if len(_CACHE) > _CACHE_MAX:
        _CACHE.clear()
    _CACHE[s] = r
    return r


_HOOKED = []


def hook_tk():
    """Canvas.create_text / itemconfigure(text=) and Label/Button text= go through tr(). Idempotent."""
    if _HOOKED:
        return
    try:
        import tkinter as tk
    except Exception:
        return
    oc, oi = tk.Canvas.create_text, tk.Canvas.itemconfigure

    def create_text(self, *a, **kw):
        if "text" in kw:
            kw["text"] = tr(kw["text"])
        return oc(self, *a, **kw)

    def itemconfigure(self, tag, cnf=None, **kw):
        if "text" in kw:
            kw["text"] = tr(kw["text"])
        return oi(self, tag, cnf, **kw)
    tk.Canvas.create_text, tk.Canvas.itemconfigure = create_text, itemconfigure
    tk.Canvas.itemconfig = itemconfigure
    for cls in (tk.Label, tk.Button, tk.Checkbutton, tk.Radiobutton):
        _wrap_widget(cls)
    _HOOKED.append(True)


def _wrap_widget(cls):
    oinit, ocfg = cls.__init__, cls.configure

    def __init__(self, master=None, cnf=None, **kw):
        if "text" in kw:
            kw["text"] = tr(kw["text"])
        if cnf is None:
            return oinit(self, master, **kw)
        return oinit(self, master, cnf, **kw)

    def configure(self, cnf=None, **kw):
        if "text" in kw:
            kw["text"] = tr(kw["text"])
        return ocfg(self, cnf, **kw)
    cls.__init__, cls.configure, cls.config = __init__, configure, configure
