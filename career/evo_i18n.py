"""Languages for the ChilledDVS EVO app (6.3, 21/12/2026): English is the source, Spanish comes from evo_i18n_es.

How it works: the app keeps writing English. Every text on its way to the screen goes through tr() (the canvas hook,
the fit and line-wrap helpers, toasts and the voice), which looks it up:
  1. the exact text (also ALL CAPS of a known text, and per line of a multi-line text);
  2. a template: "you joined {0} crews in the last 30 days" with the filled-in parts translated again;
  3. pieces joined by " · ", ": " or " - " translated one by one.
Anything not found stays English. So a missing translation never breaks a page, and English players see no change.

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
_CACHE = {}
_CACHE_MAX = 30000
_SEPS = (" \u00b7 ", ": ", " \u2014 ", " - ", " | ")
_PH = re.compile(r"\{(\d+)\}")
_WORD = re.compile(r"[A-Za-z']+")


def _first_word(s):
    m = _WORD.match(s)
    return m.group(0).lower() if m else ""


def load(table):
    """table = {"exact": {en: es}, "templates": {en_tpl: es_tpl}} (placeholders {0}, {1}, ... in both)."""
    _EXACT.clear(); _LOWER.clear(); _TPL_BY_WORD.clear(); del _TPL_OPEN[:]; _CACHE.clear()
    for en, es in (table.get("exact") or {}).items():
        if isinstance(en, str) and isinstance(es, str) and en and es:
            _EXACT[en] = es
            _LOWER.setdefault(en.lower(), es)
    for en, es in (table.get("templates") or {}).items():
        if not (isinstance(en, str) and isinstance(es, str)):
            continue
        parts = _PH.split(en)                       # literal, idx, literal, idx, ..., literal
        idx = [int(p) for p in parts[1::2]]
        if not idx or sorted(idx) != list(range(len(idx))) or set(int(i) for i in _PH.findall(es)) - set(idx):
            continue
        lits = parts[0::2]
        if not any(l.strip() for l in lits):
            continue
        rx = "".join(re.escape(l) + ("(.+?)" if k < len(idx) else "") for k, l in enumerate(lits))
        try:
            cre = re.compile(rx + r"\Z", re.S | re.I)
        except re.error:
            continue
        order = idx                                   # group k holds placeholder idx[k]
        out = (cre, es, order)
        if lits[0].strip():
            _TPL_BY_WORD.setdefault(_first_word(lits[0].lstrip()), []).append(out)
        else:
            _TPL_OPEN.append(out)
    for lst in list(_TPL_BY_WORD.values()) + [_TPL_OPEN]:
        lst.sort(key=lambda t: -len(t[0].pattern))    # the most specific template first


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


def _templ(s):
    cands = _TPL_BY_WORD.get(_first_word(s), ())
    for cre, out, order in list(cands) + _TPL_OPEN:
        m = cre.match(s)
        if not m:
            continue
        vals = {}
        for k, i in enumerate(order):
            vals[i] = tr(m.group(k + 1))
        try:
            return _PH.sub(lambda mm: vals.get(int(mm.group(1)), ""), out)
        except Exception:
            continue
    return None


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
    if _DATE.match(s) and _DATEW.search(s):
        return _DATEW.sub(lambda m: _DAYS[m.group(1)], s)
    v = _templ(s)
    if v is not None:
        return _case(s, v) if s.isupper() else v
    for sep in _SEPS:
        if sep in s:
            parts = s.split(sep)
            out = [tr(p) for p in parts]
            if out != parts:
                return sep.join(out)
    return s


_DAYS = {"Mon": "lun", "Tue": "mar", "Wed": "mi\u00e9", "Thu": "jue", "Fri": "vie", "Sat": "s\u00e1b", "Sun": "dom",
         "Monday": "lunes", "Tuesday": "martes", "Wednesday": "mi\u00e9rcoles", "Thursday": "jueves", "Friday": "viernes",
         "Saturday": "s\u00e1bado", "Sunday": "domingo", "Jan": "ene", "Feb": "feb", "Mar": "mar", "Apr": "abr", "May": "may",
         "Jun": "jun", "Jul": "jul", "Aug": "ago", "Sep": "sep", "Oct": "oct", "Nov": "nov", "Dec": "dic",
         "today": "hoy", "tomorrow": "ma\u00f1ana", "yesterday": "ayer", "Today": "Hoy", "Tomorrow": "Ma\u00f1ana",
         "Yesterday": "Ayer"}
_DATE = re.compile(r"(?:(?:%s)\b[ ,.]*|\d{1,2}(?::\d\d)?[ ,.]*)+\Z" % "|".join(sorted(_DAYS, key=len, reverse=True)))
_DATEW = re.compile(r"\b(%s)\b" % "|".join(sorted(_DAYS, key=len, reverse=True)))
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
            if tr(s) == s:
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
