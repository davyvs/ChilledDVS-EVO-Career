"""usage: extract_html.py page.html out.json : the visible text pieces (text nodes, normalised spaces) and the
title/alt/placeholder/aria-label attributes, in page order, each once."""
import html.parser, json, re, sys

class P(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip, self.out, self.seen = 0, [], set()
    def add(self, s):
        s = re.sub(r"\s+", " ", s).strip()
        if s and re.search(r"[A-Za-z]{2}", s) and s not in self.seen:
            self.seen.add(s); self.out.append(s)
    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        for k, v in attrs:
            if k in ("title", "alt", "placeholder", "aria-label") and v:
                self.add(v)
    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.skip:
            self.skip -= 1
    def handle_data(self, d):
        if not self.skip:
            self.add(d)

p = P(); p.feed(open(sys.argv[1], encoding="utf-8").read())
json.dump(p.out, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False, indent=0)
print(len(p.out), "pieces,", sum(len(x) for x in p.out), "chars")
