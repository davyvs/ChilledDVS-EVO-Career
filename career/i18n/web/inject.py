"""usage: inject.py page.html dict1.json [dict2.json ...] [--app] [--check] [--out other.html]
Puts (or replaces) one block <!-- i18n-es:start --> ... <!-- i18n-es:end --> right before </body>: the Spanish
dictionary + a small script. Spanish shows when the browser is Spanish, ?lang=es, or after a click on the ES/EN button
(remembered in localStorage). A key with {0}, {1} is a text with a name or number in it ("Follow {0}"); numbers,
dates and window.confirm() questions are done by the script. --app adds the texts the career server writes (history
lines, answers, goals) from the app dictionary. A page dictionary wins over the app one. English stays the page as written. Patches by anchor on the file as it is right now
(re-read just before writing), keeps a .bak-preES-<date> once. Idempotent."""
import datetime, hashlib, importlib, json, os, re, shutil, sys

JS = r"""(function(){
var ES=__DICT__;
var KEY='dvs_lang',SKIP={SCRIPT:1,STYLE:1,NOSCRIPT:1,TEXTAREA:1,CODE:1},ATTRS=['title','alt','placeholder','aria-label'];
var orig=new WeakMap(),attrs=new WeakMap(),lang='en',obs=null,cache=new Map(),byWord=null,open=[],title0=null;
function pick(){try{var q=new URLSearchParams(location.search).get('lang');if(q==='es'||q==='en')return q;
var s=localStorage.getItem(KEY);if(s==='es'||s==='en')return s;}catch(e){}
return ((navigator.language||'')+'').slice(0,2).toLowerCase()==='es'?'es':'en';}
function norm(s){return s.replace(/\s+/g,' ').trim();}
function has(k){return Object.prototype.hasOwnProperty.call(ES,k);}
/* numbers and dates: the same rules as num() in evo_i18n.py */
var MON={Jan:'ene',Feb:'feb',Mar:'mar',Apr:'abr',May:'may',Jun:'jun',Jul:'jul',Aug:'ago',Sep:'sep',Sept:'sep',Oct:'oct',Nov:'nov',Dec:'dic',
 January:'enero',February:'febrero',March:'marzo',April:'abril',June:'junio',July:'julio',August:'agosto',September:'septiembre',
 October:'octubre',November:'noviembre',December:'diciembre'};
var DAY={Mon:'lun',Tue:'mar',Wed:'mi\u00e9',Thu:'jue',Fri:'vie',Sat:'s\u00e1b',Sun:'dom',Monday:'lunes',Tuesday:'martes',Wednesday:'mi\u00e9rcoles',
 Thursday:'jueves',Friday:'viernes',Saturday:'s\u00e1bado',Sunday:'domingo',today:'hoy',tomorrow:'ma\u00f1ana',yesterday:'ayer',Today:'Hoy',Tomorrow:'Ma\u00f1ana',Yesterday:'Ayer'};
function alt(o){return Object.keys(o).sort(function(a,b){return b.length-a.length;}).join('|');}
var DM=new RegExp('\\b(\\d{1,2}) ('+alt(MON)+')\\b','g'),DW=new RegExp('\\b('+alt(DAY)+')\\b','g'),
 DATE=new RegExp('^(?:(?:'+alt(DAY)+'|'+alt(MON)+')\\b[ ,.]*|\\d{1,4}(?::\\d\\d)?[ ,.]*)+$');
function num(s){if(!/\d/.test(s))return s;
 s=s.replace(/\u20ac([\d,]+)\u2013([\d,]*\d)/g,function(m,a,b){return (a+'\u2013'+b).replace(/,/g,'.')+' \u20ac';});
 s=s.replace(/(^|[^\w.,\u20ac])([+\-\u2212]?)\u20ac(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?([kM]?)(?![\w,.]*\d)/g,function(m,b,g,n,d,k){
  return b+g+n.replace(/,/g,'.')+(d||'').replace('.',',')+k+' \u20ac';});
 s=s.replace(/(^|[^\w.,:])(\d{1,3}(?:,\d{3})+)(\.\d+)?(?![\w,]| ?\u20ac)/g,function(m,b,n,d){return b+n.replace(/,/g,'.')+(d||'').replace('.',',');});
 s=s.replace(/(^|[^\w.,:])(\d+)\.(\d{1,2})(?= ?(?:km|km\/h|m|L|%|kg|pts)(?!\w))/g,'$1$2,$3');
 s=s.replace(/\b(\d{4})-(0\d|1[0-2])-([0-2]\d|3[01])\b/g,'$3/$2/$1').replace(/(^|[^\d-])(0\d|1[0-2])-([0-2]\d|3[01])(?= \d\d:\d\d)/g,'$1$3/$2').replace(/^(0\d|1[0-2])-([0-2]\d|3[01])$/,'$2/$1');
 return s.replace(DM,function(m,d,w){return d+' '+(w.length>4?'de ':'')+MON[w];});}
/* texts with a name or a number in them: "Follow {0}". A {n} the Spanish leaves out is an English plural */
function word(s){var m=/^[^A-Za-z]*([A-Za-z']+)/.exec(s);return m?m[1].toLowerCase():'';}
function build(){byWord={};Object.keys(ES).forEach(function(k){if(!/\{\d+\}/.test(k))return;
 var parts=k.split(/\{(\d+)\}/),idx=[],rx='',size=0,abc=0,i;
 for(i=0;i<parts.length;i++){if(i%2===0){size+=parts[i].length;abc+=parts[i].replace(/[^A-Za-z]/g,'').length;rx+=parts[i].replace(/[.*+?^${}()|[\]\\\/]/g,'\\$&');}
  else{idx.push(+parts[i]);rx+=ES[k].indexOf('{'+parts[i]+'}')<0&&/[A-Za-z]$/.test(parts[i-1])&&!/^[A-Za-z]/.test(parts[i+1])?(/[sxzho]$/i.test(parts[i-1])?'((?:e?s|y|ies)?)':'((?:s|y|ies)?)')+'(?![A-Za-z\u00c0-\u024f])':parts[i-1].slice(-1)==='/'||parts[i+1].charAt(0)==='/'?'([^ ,]+?)':'([^]+?)';}}
 var t={rx:new RegExp('^'+rx+'$'),es:ES[k],idx:idx,size:size,thin:abc<5&&!/[A-Za-z]/.test(parts[0])};
 if(/[A-Za-z]/.test(parts[0]))(byWord[word(parts[0])]=byWord[word(parts[0])]||[]).push(t);else open.push(t);});
 function by(a,b){return b.size-a.size||a.idx.length-b.idx.length;}
 for(var w in byWord)byWord[w].sort(by);open.sort(by);}
/* a line end after every sentence; "St. Vith" and "Dr. No" are not the end of one */
function lines(s){return s.replace(/([.?!]["\u201d)]?) (?=\S)/g,function(m,p,i){return p==='.'&&/(^|[ (])[A-Z][a-z]{0,2}$/.test(s.slice(Math.max(0,i-4),i))?m:p+'\n';});}
function templ(s,lax){if(!byWord)build();var w=word(s),c=(Object.prototype.hasOwnProperty.call(byWord,w)?byWord[w]:[]).concat(open);
 for(var i=0;i<c.length;i++){var t=c[i],m;if(t.thin&&s.length>160||!(m=t.rx.exec(s)))continue;var v={},bad=false;
  for(var j=0;j<t.idx.length;j++){var a=m[j+1],b;if(!lax&&!has(a)&&(t.thin&&/, /.test(a)||/: /.test(a)||lines(a)!==a||/(^| )[\u00b7\u2192]( |$)/.test(a))){bad=true;break;}b=tr(a);v[t.idx[j]]=b;if(a===b&&(t.thin&&/^[a-z]{3}/.test(a)&&!/\d/.test(a)||(t.thin||!lax)&&/[a-z] [a-z']+ [a-z]/.test(a)))bad=true;}
  if(!bad)return num(t.es.replace(/\{(\d+)\}/g,function(x,n){return v[n]===undefined?'':v[n];}));}
 return null;}
function split(s,re,glue,all){var p=s.split(re);if(p.length<2)return null;var o=p.map(tr);
 if(all&&o.some(function(x,i){return x===p[i]&&!/^[A-Z0-9]\S*$/.test(x);}))return null;return o.join('\n')===p.join('\n')?null:o.join(glue);}
function tr(s){if(!s)return s;var r=cache.get(s);if(r===undefined){r=find(s);if(cache.size>4000)cache.clear();cache.set(s,r);}return r;}
function find(s){if(has(s))return ES[s];
 var e=/^(.*?)( ?\u2192|\u2026|[.!?:;,])$/.exec(s);if(e&&has(e[1]))return ES[e[1]]+e[2];
 var l=/^([+\-\u00b7(,;] ?)(.+)$/.exec(s);if(l&&has(l[2]))return l[1]+ES[l[2]];
 if(DATE.test(s)&&/[A-Za-z]/.test(s))return num(s).replace(DW,function(m){return DAY[m];});
 if(!/[A-Za-z]/.test(s))return num(s);
 var t=templ(s);if(t!==null)return t;
 if(e&&!/[!?]/.test(e[2])){t=templ(e[1]);if(t!==null)return t+e[2];}
 t=split(s,' \u00b7 ',' \u00b7 ');if(t!==null)return t;
 t=split(s,' \u2192 ',' \u2192 ');if(t!==null)return t;
 var q=lines(s);       /* sentence by sentence */
 if(q!==s){t=split(q,'\n',' ');if(t!==null)return t;}
 t=split(s,': ',': ');if(t!==null)return t;t=split(s,', ',', ',true);if(t!==null)return t;
 t=templ(s,true);return t===null?num(s):t;}
function full(s){return String(s).split('\n').map(function(x){return tr(norm(x));}).join('\n');}
function doText(n,to){var p=n.parentNode,r=orig.get(n),v=n.nodeValue;if(!p||SKIP[p.nodeName]||(p.closest&&p.closest('[data-no-es]')))return;
 if(to==='es'){if(r&&r.es===v)return;var k=norm(v);if(!k)return;var x=tr(k);if(x===k){orig.delete(n);return;}
  x=v.match(/^\s*/)[0]+x+v.match(/\s*$/)[0];orig.set(n,{en:v,es:x});n.nodeValue=x;}
 else if(r){if(v===r.es)n.nodeValue=r.en;orig.delete(n);}}
function doEl(el,to){if(el.closest&&el.closest('[data-no-es]'))return;var r=attrs.get(el);
 for(var i=0;i<ATTRS.length;i++){var a=ATTRS[i],v=el.getAttribute(a),o=r&&r[a];
 if(to==='es'){if(!v||(o&&o.es===v))continue;var k=norm(v),x=tr(k);if(x!==k){if(!r)attrs.set(el,r={});r[a]={en:v,es:x};el.setAttribute(a,x);}}
 else if(o&&v===o.es)el.setAttribute(a,o.en);}
 if(to!=='es')attrs.delete(el);}
function walk(root,to){if(root.nodeType===3){doText(root,to);return;}if(root.nodeType!==1||SKIP[root.nodeName])return;
 doEl(root,to);var w=document.createTreeWalker(root,NodeFilter.SHOW_ELEMENT|NodeFilter.SHOW_TEXT,null),n;
 while((n=w.nextNode())){if(n.nodeType===3)doText(n,to);else doEl(n,to);}}
function apply(to){lang=to;document.documentElement.lang=to;if(obs){obs.disconnect();obs=null;}
 if(to==='es'){var t=tr(norm(document.title||''));if(t!==document.title){title0=[document.title,t];document.title=t;}}
 else if(title0){if(document.title===title0[1])document.title=title0[0];title0=null;}
 walk(document.body,to);if(to==='es'&&window.MutationObserver){obs=new MutationObserver(function(ms){
  for(var i=0;i<ms.length;i++){var m=ms[i];if(m.type==='characterData')doText(m.target,'es');else if(m.type==='attributes')doEl(m.target,'es');
   else for(var j=0;j<m.addedNodes.length;j++)walk(m.addedNodes[j],'es');}});
  obs.observe(document.body,{childList:true,subtree:true,characterData:true,attributes:true,attributeFilter:ATTRS});}
 btn.textContent=to==='es'?'EN':'ES';btn.title=to==='es'?'English':'Espa\u00f1ol';}
var ask=window.confirm;if(ask)window.confirm=function(t){return ask.call(window,lang==='es'?full(t):t);};
var btn=document.createElement('button');btn.type='button';btn.setAttribute('data-no-es','');
btn.style.cssText='position:fixed;right:14px;bottom:14px;z-index:2147483000;font:700 12px/1 system-ui,Segoe UI,sans-serif;'+
 'letter-spacing:.06em;padding:9px 11px;border-radius:8px;border:1px solid rgba(255,255,255,.25);background:rgba(10,12,17,.85);'+
 'color:#fff;cursor:pointer;backdrop-filter:blur(4px)';
btn.onclick=function(){var to=lang==='es'?'en':'es';try{localStorage.setItem(KEY,to);}catch(e){}apply(to);};
function start(){document.body.appendChild(btn);apply(pick());}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',start);else start();
})();"""

START, END = "<!-- i18n-es:start -->", "<!-- i18n-es:end -->"
SERVER = ("evo_career.py", "evo_crews.py", "evo_challenges.py", "evo_progress.py", "evo_actions.py")


def block(d):
    js = JS.replace("__DICT__", json.dumps(d, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/"))
    return START + "\n<script>\n" + js + "\n</script>\n" + END + "\n"


# modules with an ES of their own whose texts the career server writes into pages (history lines, answers, goals)
MODULES = ("evo_abuse", "evo_appstart", "evo_condition", "evo_groups_app", "evo_missions", "evo_newjobs", "evo_property", "evo_ring_app",
           "evo_social_app", "evo_speedrules", "evo_stars_app", "evo_stops_app", "evo_story")


def app_texts():
    """What evo_career and the modules around it write into the documents of the page, with its Spanish."""
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, os.path.join(here, os.pardir, os.pardir))
    from evo_i18n_es import TABLE
    with open(os.path.join(here, os.pardir, "catalogue.json"), encoding="utf-8") as f:
        cat = json.load(f)
    d = {}
    for kind in ("exact", "templates"):
        for en, where in cat[kind].items():
            es = TABLE[kind].get(en)
            if es and str(where).split(":")[0] in SERVER and "\n" not in en:
                d[re.sub(r"\s+", " ", en).strip()] = re.sub(r"\s+", " ", es).strip()
    with open(os.path.join(here, os.pardir, "extra.json"), encoding="utf-8") as f:
        extra = json.load(f)
    for en, es in list(extra["exact"].items()) + list(extra["templates"].items()):
        d.setdefault(re.sub(r"\s+", " ", en).strip(), re.sub(r"\s+", " ", es).strip())
    for name in MODULES:                                       # 22/12: the features that bring their own Spanish
        own = importlib.import_module(name).ES
        for en, es in [kv for q in ("exact", "templates") for kv in own.get(q, {}).items()] if "exact" in own else own.items():
            if isinstance(es, str) and "\n" not in en:
                d.setdefault(re.sub(r"\s+", " ", en).strip(), re.sub(r"\s+", " ", es).strip())
    return d


def words(files, app=False):
    """{english: spanish} of a page: its own dictionaries, on top of the app texts when asked for."""
    d = app_texts() if app else {}
    for f in files:
        with open(f, encoding="utf-8") as h:
            src = json.load(h)
        for k, v in src.items():
            k2 = re.sub(r"\s+", " ", k).strip()
            if isinstance(v, str) and v != k and k2:
                d[k2] = re.sub(r"\s+", " ", v).strip()          # "" = this piece is not needed in Spanish
    return d


def main(argv):
    check = "--check" in argv
    out = None
    if "--out" in argv:
        out = argv[argv.index("--out") + 1]
        argv = [a for i, a in enumerate(argv) if a != "--out" and (i == 0 or argv[i - 1] != "--out")]
    args = [a for a in argv if not a.startswith("--")]
    page, dicts = args[0], args[1:]
    d = words(dicts, "--app" in argv)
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
