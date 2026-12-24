"""The files that the scripts of a page name, for share_page.py: a list such as [{name: "Green tea", img: "img/green.png"}]
that is drawn later is as much a part of the page as <img src="img/green.png">.

names(text) finds them; what counts is only a name that stands by itself (in quotes, in markup, in url()), never a word of a
sentence or of a comment. INSIDE is the small script that gives the page those files from inside the one HTML file."""
from __future__ import annotations

import json
import re

PICTURE = {"png", "jpg", "jpeg", "gif", "webp", "svg", "ico", "avif", "bmp"}
MEDIA = PICTURE | {"mp3", "wav", "ogg", "m4a", "mp4", "webm", "ogv", "mov", "woff", "woff2", "ttf", "otf", "vtt", "glb", "gltf", "css"}
_COMMENT = re.compile(r"/\*.*?\*/|(?<![:\"'`\\\w])//[^\n]*", re.S)
_QUOTED = re.compile(r"(?<=[\"'`])[^\"'`\n<>]{1,300}(?=\\?[\"'`])")               # what stands between two quotes, whichever they belong to
_MARKUP = re.compile(r"(?i)\b(?:src|href|poster|srcset|data-[\w-]+)=\\?[\"']?([^\s\"'`<>+$\\]{1,300})|url\(\s*\\?[\"']?([^\"'`)\n$\\]{1,300})")
_LOADS = re.compile(r"(?:\bfetch\(\s*|\bnew\s+(?:Audio|Request)\(\s*|\.(?:src|poster)\s*=\s*|\.(?:json|csv|tsv|text|xml|getJSON|get|ajax|load)\(\s*|\.open\(\s*[\"'`]\w+[\"'`]\s*,\s*)"
                    r"[\"'`]([^\"'`\n$<>]{1,300})[\"'`]")
_LOADS_NAME = re.compile(r"(?:\bfetch|\.(?:json|csv|tsv|text|xml|getJSON|get|ajax|load))\(\s*([A-Za-z_$][\w$]*)\s*[,)]|\.open\(\s*[\"'`]\w+[\"'`]\s*,\s*([A-Za-z_$][\w$]*)")
_CODE = re.compile(r"(?:\bfrom\s*|\bimport\s*\(?\s*|\bnew\s+(?:Worker|SharedWorker|URL)\(\s*|\bimportScripts\(\s*)[\"'`]([^\"'`\n$<>]{1,300})[\"'`]")
# "img/" + p.img, "img/" + n + ".png", `img/${n}.png`: the part before, the part after
_JOINED = re.compile(r"(?<=[\"'`(= ])([^\s\"'`<>()=]{0,200})\\?[\"'`]\s*\+\s*[^\"'`\n;]{1,80}?(?:\+\s*[\"'`]([^\s\"'`<>()]{0,60})|(?=[;,)\n\]}]))")
_FILLED = re.compile(r"(?<=[\"'`(= ])([^\s\"'`<>()=$]{0,200})\$\{[^}\n]{1,80}\}([^\s\"'`<>()$]{0,60})")


class Names:
    def __init__(self):
        self.plain, self.loads, self.code, self.parts = [], set(), [], []


def names(text: str) -> Names:
    """plain: every name that stands by itself; loads: those of them the script asks for as data; code: other scripts it
    loads; parts: (before, after) of names that are put together."""
    out, text = Names(), _COMMENT.sub(" ", text.replace("\\/", "/"))
    out.code = [m.group(1) for m in _CODE.finditer(text)]
    found = [m.group(0).rstrip("\\") for m in _QUOTED.finditer(text)]
    for m in _MARKUP.finditer(text):
        found += [x.split()[0] for x in (m.group(1) or m.group(2)).split(",") if x.split()]
    found += [x.split()[0] for f in found if ", " in f for x in f.split(",") if x.split()]        # srcset="a.png 1x, b.png 2x"
    out.plain = [f for f in dict.fromkeys(f.strip() for f in found) if f]
    out.loads = {m.group(1) for m in _LOADS.finditer(text)}
    for m in _LOADS_NAME.finditer(text):
        if d := re.search(r"(?<![\w$.])" + re.escape(m.group(1) or m.group(2)) + r"\s*=\s*[\"'`]([^\"'`\n$<>]{1,300})[\"'`]", text):
            out.loads.add(d.group(1))
    out.parts = [(a, b or "") for a, b in dict.fromkeys(m.groups() for rx in (_JOINED, _FILLED) for m in rx.finditer(text))
                 if "/" in a or ext(b or "") in MEDIA]
    return out


def ext(name: str) -> str:
    name = re.split(r"[?#]", str(name))[0]
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def words(text: str) -> str:
    """A text to look for a file's name in: "Green tea", "green-tea" and "green_tea" are one."""
    return "-" + re.sub(r"[^\w.%]+|_+", "-", re.sub(r"(?s)<!--.*?-->", " ", _COMMENT.sub(" ", text)).lower()) + "-"


def is_said(name: str, said: str) -> bool:
    """Does the page say this part of a file's name anywhere? A number is counted up to, not said."""
    w = words(name).strip("-")
    return bool(w) and (w.isdigit() or any(f"-{x}{e}" in said for x in {w, w.rsplit(".", 1)[0]} for e in ("-", ".")))


# Gives the page the files that its scripts name. An address the page sets on a picture, a sound, a style or a request is
# looked up and answered from here; what a script reads back is still the name it set.
INSIDE = """<script>(()=>{const files=/*FILES*/,names=/*NAMES*/,back=new Map(files.map((f,i)=>[f,i])),first={};let at,base;
for(const n in names)first[names[n]]??=n;
const abs=u=>{try{return new URL(u,document.baseURI).href.split(/[?#]/)[0]}catch{return""}};
const get=u=>{if(u==null||/^\\s*(data|blob|https?):/i.test(u))return u;if(base!==document.baseURI){base=document.baseURI;at=new Map(Object.keys(names).map(n=>[abs(n),names[n]]))}
const i=Object.hasOwn(names,u)?names[u]:at.get(abs(u));return i===undefined?u:files[i]};
const name=v=>back.has(v)?abs(first[back.get(v)]):v;
const set=v=>/data:/.test(v)?v:v.replace(/[^\\s,]+/g,get),css=v=>v.replace(/url\\(\\s*(["']?)(.*?)\\1\\s*\\)/g,(m,q,u)=>{const g=get(u);return g===u?m:'url("'+g+'")'});
const one=(k,v)=>k==="srcset"?set(v):k==="style"?css(v):get(v);
const has=(el,k)=>k!=="href"&&k!=="xlink:href"||/^(image|link|feImage)$/i.test(el.localName);
const keys=["src","poster","srcset","style","href","xlink:href"],put=Element.prototype.setAttribute,read=Element.prototype.getAttribute;
Element.prototype.setAttribute=function(k,v){const n=String(k).toLowerCase();return put.call(this,k,keys.includes(n)&&has(this,n)?one(n,String(v)):v)};
Element.prototype.getAttribute=function(k){const v=read.call(this,k);return String(k).toLowerCase()==="src"&&v&&back.has(v)?first[back.get(v)]:v};
for(const[c,k]of[["HTMLImageElement","src"],["HTMLMediaElement","src"],["HTMLSourceElement","src"],["HTMLScriptElement","src"],["HTMLVideoElement","poster"],["HTMLLinkElement","href"],["HTMLImageElement","srcset"]]){
const p=window[c]?.prototype,d=p&&Object.getOwnPropertyDescriptor(p,k);if(d?.set)Object.defineProperty(p,k,{...d,get(){return name(d.get.call(this))},set(v){d.set.call(this,one(k,String(v)))}})}
const drawn={},sprite=el=>{const v=read.call(el,"href")||read.call(el,"xlink:href")||"",g=v[0]==="#"?v:get(v);if(g===v||!g.startsWith("data:image/svg"))return;
if(!drawn[g]){const b=document.createElement("div");b.style.display="none";b.innerHTML=new TextDecoder().decode(Uint8Array.from(atob(g.split(",")[1].split("#")[0]),c=>c.charCodeAt(0)));document.documentElement.append(b);drawn[g]=1}
put.call(el,"href","#"+(v.split("#")[1]||""));el.removeAttribute("xlink:href")};
const fix=el=>{if(el.localName==="use")return sprite(el);for(const k of keys){const v=read.call(el,k);if(v&&has(el,k)){const g=one(k,v);if(g!==v){put.call(el,k,g);if(el.localName==="source")el.parentNode?.load?.()}}}
if(el.localName==="style"){const g=css(el.textContent);if(g!==el.textContent)el.textContent=g}};
const all=el=>{if(el.nodeType===1){fix(el);el.querySelectorAll("[src],[poster],[srcset],[style],image,use,link,style").forEach(fix)}};
const opts={subtree:true,childList:true,attributes:true,attributeFilter:keys};
const watch=new MutationObserver(l=>l.forEach(m=>{if(m.type==="attributes")fix(m.target);else{m.addedNodes.forEach(all);if(m.target.localName==="style")fix(m.target)}}));watch.observe(document,opts);
const shadow=Element.prototype.attachShadow;Element.prototype.attachShadow=function(o){const r=shadow.call(this,o);watch.observe(r,opts);return r};
const ask=window.fetch;window.fetch=(r,o)=>{const u=r instanceof Request?r.url:String(r),g=get(u);return g===u?ask(r,o):ask(g)};
const open=XMLHttpRequest.prototype.open;XMLHttpRequest.prototype.open=function(m,u,...a){return open.call(this,m,get(String(u)),...a)};
const Sound=window.Audio;window.Audio=function(u){const a=new Sound();if(u!==undefined)a.src=u;return a};window.Audio.prototype=Sound.prototype})()</script>"""


def inside(held: dict) -> str:
    """The script for {name as the page says it: the file as a data: address}."""
    files = list(dict.fromkeys(held.values()))
    at = {f: i for i, f in enumerate(files)}
    put = lambda x: json.dumps(x, ensure_ascii=True).replace("<", "\\u003c")      # noqa: E731
    parts = re.split(r"/\*(?:FILES|NAMES)\*/", INSIDE)
    return parts[0] + put(files) + parts[1] + put({n: at[f] for n, f in held.items()}) + parts[2]
