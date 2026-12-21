"""Catalogue of texts to translate: python -I extract.py <stage62> <website> <out.json>
exact: plain strings that look like words for people; templates: f-strings, %-strings and .format strings with
their filled-in parts as {0}, {1}, ... Each entry keeps where it came from (file:line) for the translators."""
import ast, json, os, re, sys

APP = ["evo_drift.py", "evo_menu2.py", "evo_rp_app.py", "evo_rp.py", "evo_world.py"]
ENGINE = ["evo_career.py", "evo_crews.py", "evo_challenges.py", "evo_progress.py", "evo_police.py", "evo_rp_career.py"]
SITE = ["evo_actions.py"]

IDENT = re.compile(r"^[a-z0-9_.\-/\\:%{}]+$")
CODEISH = re.compile(r"(^\s*\[|\\x|\x00|^[#.]|\.(py|json|exe|txt|zip|log|png|wav|ini)\b|https?://|[A-Za-z]:[\\/]|^--|=>|==|\(\)|^[A-Z_]{3,}$|_[a-z]+_|[a-z]+_[a-z]+)")


def wordy(s):
    if not s or len(s) > 400 or not re.search(r"[A-Za-z]{2}", s):
        return False
    if IDENT.match(s) or CODEISH.search(s):
        return False
    if " " not in s.strip():
        return bool(re.match(r"^[A-Z][a-z]+[.!?:]?$|^[A-Z][A-Z]+$", s.strip())) and len(s.strip()) > 1
    return True


def joined(n):
    """f-string -> template with {i}, or None."""
    out, k = [], 0
    for v in n.values:
        if isinstance(v, ast.Constant) and isinstance(v.value, str):
            out.append(v.value.replace("{", "{{").replace("}", "}}"))
        elif isinstance(v, ast.FormattedValue):
            out.append("{%d}" % k); k += 1
        else:
            return None
    t = "".join(out)
    lit = re.sub(r"\{\d+\}", "", t)
    if k == 0 or not re.search(r"[A-Za-z]{2}", lit) or len(t) > 400:
        return None
    if CODEISH.search(lit) and not re.search(r"[a-z]{3,} [a-z]{3,}", lit):
        return None
    if not re.search(r"[A-Za-z]{2,}[ ,.:!?]", lit + " "):
        return None
    if "{{" in t or "}}" in t:
        return None
    return t


def pct(s):
    if not re.search(r"%[sd]|%\.\d+f|%\(", s):
        return None
    k = [0]

    def rep(m):
        r = "{%d}" % k[0]; k[0] += 1; return r
    t = re.sub(r"%\([a-z_]+\)[sd]|%[sd]|%\.\d+f|%\d*d", rep, s)
    return t if k[0] else None


def fmt(s):
    if "{" not in s or not re.search(r"\{[a-z_0-9]*(:[^}]*)?\}", s):
        return None
    k = [0]

    def rep(m):
        r = "{%d}" % k[0]; k[0] += 1; return r
    return re.sub(r"\{[a-z_0-9]*(:[^}]*)?\}", rep, s)


def walk(path, tag, exact, tpl):
    src = open(path, encoding="utf-8").read()
    tree = ast.parse(src)
    docs = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module)):
            b = getattr(n, "body", None)
            if b and isinstance(b[0], ast.Expr) and isinstance(b[0].value, ast.Constant):
                docs.add(id(b[0].value))
    inside = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.JoinedStr):
            for v in n.values:
                inside.add(id(v))
            t = joined(n)
            if t:
                tpl.setdefault(t, f"{tag}:{n.lineno}")
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs and id(n) not in inside:
            s = n.value
            if "\n" in s.strip():
                continue
            t = pct(s) or fmt(s)
            if t and wordy(re.sub(r"\{\d+\}", "x", t)):
                tpl.setdefault(t, f"{tag}:{n.lineno}")
            elif wordy(s):
                exact.setdefault(s, f"{tag}:{n.lineno}")


def main(stage, site, out):
    exact, tpl = {}, {}
    for f in APP + ENGINE:
        p = os.path.join(stage, f)
        if os.path.exists(p):
            walk(p, f, exact, tpl)
    for f in SITE:
        p = os.path.join(site, f)
        if os.path.exists(p):
            walk(p, f, exact, tpl)
    json.dump({"exact": exact, "templates": tpl}, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    by = {}
    for d in (exact, tpl):
        for v in d.values():
            by[v.split(":")[0]] = by.get(v.split(":")[0], 0) + 1
    print("exact", len(exact), "templates", len(tpl), by)


if __name__ == "__main__":
    main(*sys.argv[1:4])
