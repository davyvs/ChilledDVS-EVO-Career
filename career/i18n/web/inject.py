"""usage: inject.py page.html dict1.json [dict2.json ...] [--check] [--out other.html]
Puts (or replaces) one block <!-- i18n-es:start --> ... <!-- i18n-es:end --> right before </body>: the Spanish
dictionary + a small script. Spanish shows when the browser is Spanish, ?lang=es, or after a click on the ES/EN button
(remembered in localStorage). English stays the page as written. Patches by anchor on the file as it is right now
(re-read just before writing), keeps a .bak-preES-<date> once. Idempotent."""
import datetime, hashlib, json, os, re, shutil, sys

JS = r"""(function(){
var ES=__DICT__;
var KEY='dvs_lang',SKIP={SCRIPT:1,STYLE:1,NOSCRIPT:1,TEXTAREA:1,CODE:1},ATTRS=['title','alt','placeholder','aria-label'];
var orig=new WeakMap(),lang='en',obs=null;
function pick(){try{var q=new URLSearchParams(location.search).get('lang');if(q==='es'||q==='en')return q;
var s=localStorage.getItem(KEY);if(s==='es'||s==='en')return s;}catch(e){}
return ((navigator.language||'')+'').slice(0,2).toLowerCase()==='es'?'es':'en';}
function norm(s){return s.replace(/\s+/g,' ').trim();}
function doText(n,to){var p=n.parentNode;if(!p||SKIP[p.nodeName]||(p.closest&&p.closest('[data-no-es]')))return;
 if(to==='es'){var v=n.nodeValue,k=norm(v);if(!k||!ES.hasOwnProperty(k))return;
  if(!orig.has(n))orig.set(n,v);var m=v.match(/^\s*/)[0],e=v.match(/\s*$/)[0];var t=m+ES[k]+e;if(v!==t)n.nodeValue=t;}
 else if(orig.has(n)){n.nodeValue=orig.get(n);orig.delete(n);}}
function doEl(el,to){for(var i=0;i<ATTRS.length;i++){var a=ATTRS[i],o='data-en-'+a;
 if(to==='es'){var v=el.getAttribute(a);if(v&&ES.hasOwnProperty(norm(v))){if(!el.hasAttribute(o))el.setAttribute(o,v);el.setAttribute(a,ES[norm(v)]);}}
 else if(el.hasAttribute(o)){el.setAttribute(a,el.getAttribute(o));el.removeAttribute(o);}}}
function walk(root,to){if(root.nodeType===3){doText(root,to);return;}if(root.nodeType!==1||SKIP[root.nodeName])return;
 doEl(root,to);var w=document.createTreeWalker(root,NodeFilter.SHOW_ELEMENT|NodeFilter.SHOW_TEXT,null),n;
 while((n=w.nextNode())){if(n.nodeType===3)doText(n,to);else doEl(n,to);}}
function apply(to){lang=to;document.documentElement.lang=to;if(obs){obs.disconnect();obs=null;}
 walk(document.body,to);if(to==='es'&&window.MutationObserver){obs=new MutationObserver(function(ms){
  for(var i=0;i<ms.length;i++){var m=ms[i];if(m.type==='characterData')doText(m.target,'es');
   else for(var j=0;j<m.addedNodes.length;j++)walk(m.addedNodes[j],'es');}});
  obs.observe(document.body,{childList:true,subtree:true,characterData:true});}
 btn.textContent=to==='es'?'EN':'ES';btn.title=to==='es'?'English':'Espa\u00f1ol';}
var btn=document.createElement('button');btn.type='button';btn.setAttribute('data-no-es','');
btn.style.cssText='position:fixed;right:14px;bottom:14px;z-index:2147483000;font:700 12px/1 system-ui,Segoe UI,sans-serif;'+
 'letter-spacing:.06em;padding:9px 11px;border-radius:8px;border:1px solid rgba(255,255,255,.25);background:rgba(10,12,17,.85);'+
 'color:#fff;cursor:pointer;backdrop-filter:blur(4px)';
btn.onclick=function(){var to=lang==='es'?'en':'es';try{localStorage.setItem(KEY,to);}catch(e){}apply(to);};
function start(){document.body.appendChild(btn);apply(pick());}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',start);else start();
})();"""

START, END = "<!-- i18n-es:start -->", "<!-- i18n-es:end -->"


def block(d):
    js = JS.replace("__DICT__", json.dumps(d, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/"))
    return START + "\n<script>\n" + js + "\n</script>\n" + END + "\n"


def main(argv):
    check = "--check" in argv
    out = None
    if "--out" in argv:
        out = argv[argv.index("--out") + 1]
        argv = [a for i, a in enumerate(argv) if a != "--out" and (i == 0 or argv[i - 1] != "--out")]
    args = [a for a in argv if not a.startswith("--")]
    page, dicts = args[0], args[1:]
    d = {}
    for f in dicts:
        for k, v in json.load(open(f, encoding="utf-8")).items():
            k2 = re.sub(r"\s+", " ", k).strip()
            if isinstance(v, str) and v.strip() and v != k and k2:
                d[k2] = re.sub(r"\s+", " ", v).strip()
    raw = open(page, "rb").read()
    s = raw.decode("utf-8")
    if START in s:
        a, b = s.index(START), s.index(END) + len(END)
        b += 1 if s[b:b + 1] == "\n" else 0
        s2 = s[:a] + block(d) + s[b:]
    else:
        assert s.count("</body>") == 1, "need exactly one </body>"
        s2 = s.replace("</body>", block(d) + "</body>")
    print(f"{os.path.basename(page)}: {len(d)} pieces, {len(s2) - len(s):+d} bytes", "(check only)" if check else "")
    if check:
        return
    target = out or page
    if target == page:
        if hashlib.sha256(open(page, "rb").read()).digest() != hashlib.sha256(raw).digest():
            sys.exit("the page changed while patching: run again")
        bak = page + ".bak-preES-" + datetime.date.today().strftime("%Y%m%d")
        if not os.path.exists(bak):
            shutil.copy2(page, bak)
    open(target, "wb").write(s2.encode("utf-8"))


if __name__ == "__main__":
    main(sys.argv[1:])
