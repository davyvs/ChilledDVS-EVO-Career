"""usage: merge.py [career folder]. Merge i18n/out/b*.json (+ extra.json) into evo_i18n_es.py (TABLE). Checks placeholders; reports problems."""
import json, glob, os, re, sys, pprint
I = os.path.dirname(os.path.abspath(__file__)); ST = sys.argv[1] if len(sys.argv) > 1 else os.path.join(I, "..")   # where evo_i18n_es.py goes
cat = json.load(open(os.path.join(I, "catalogue.json"), encoding="utf-8"))
exact, tpl, bad, same, missing = {}, {}, [], 0, 0
out = {}
for f in sorted(glob.glob(os.path.join(I, "out", "b*.json"))):
    out.update(json.load(open(f, encoding="utf-8")))
PH = re.compile(r"\{(\d+)\}")
for kind, src in (("E", cat["exact"]), ("T", cat["templates"])):
    for en in src:
        es = out.get(en)
        if not isinstance(es, str) or not es.strip():
            missing += 1; continue
        if es == en:
            same += 1; continue
        if kind == "T":
            a, b = set(PH.findall(en)), set(PH.findall(es))
            if not b <= a or PH.sub("", es).count("{") or PH.sub("", es).count("}"):
                bad.append((en, es)); continue
            tpl[en] = es
        else:
            if PH.search(es) or es.count("{") != en.count("{"):
                bad.append((en, es)); continue
            exact[en] = es
ex = json.load(open(os.path.join(I, "extra.json"), encoding="utf-8"))      # hand-made: chips, short labels
exact.update(ex.get("exact", {})); tpl.update(ex.get("templates", {}))
with open(os.path.join(ST, "evo_i18n_es.py"), "w", encoding="utf-8") as fh:
    fh.write('"""Spanish for the ChilledDVS EVO app (6.3): English -> Espa\u00f1ol. Made by i18n/merge.py from the\n'
             'translated batches; fix a line here and in i18n/out, or run merge.py again."""\n\n')
    fh.write("TABLE = ")
    fh.write(pprint.pformat({"exact": exact, "templates": tpl}, width=118, sort_dicts=True))
    fh.write("\n")
print("exact", len(exact), "templates", len(tpl), "unchanged", same, "missing", missing, "rejected", len(bad))
for en, es in bad[:12]:
    print("  BAD", repr(en)[:70], "->", repr(es)[:70])
