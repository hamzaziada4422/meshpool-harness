"""python-pptx kit for the code-mode deck writer (codedeck.py): the model writes a short script against these helpers
and the script is run, so every shape is placed by the author instead of a fixed archetype. Seed: the helper file the
plain-model decks were built with in the 8 Dec 2026 head-to-head (blind MD 7.75 against the pipeline's 5.25).
Everything is in inches on a 13.333 x 7.5 slide. set_theme() swaps the palette and font for a client's colours."""
from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_TICK_LABEL_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.ns import qn
from lxml import etree
try:
    from .axis_ids import every_chart, positive_axis_ids
except ImportError:          # a deck script imports this file as plain `kit`, with its folder on the path
    from axis_ids import every_chart, positive_axis_ids
SKIPPED: list = []          # errors the kit carried on past, for a person reading a failed run
import math
import re

NAVY=RGBColor(0x1B,0x2A,0x4A); GREY=RGBColor(0x5B,0x64,0x70); LG=RGBColor(0xF1,0xF3,0xF6)
MG=RGBColor(0xC5,0xCB,0xD3); ACC=RGBColor(0xD9,0x6B,0x00); WHITE=RGBColor(255,255,255)
BLUEG=RGBColor(0x8A,0x96,0xA8)
FONT='Calibri'

MASTER=False      # True once new_prs() opened the client's own master: frames and covers then use its layouts and placeholders

def scale_to_kit(p):
    """A 16:9 template of another size (10 x 5.625 in is common) is scaled to the kit's 13.333 x 7.5: every position, size, font size, margin
    and table dimension of its slides, layouts and masters is multiplied, so the client's design carries over at the kit's coordinates."""
    w,h=p.slide_width,p.slide_height
    if abs(w-Inches(13.333))<Inches(0.05): return False
    f=Inches(13.333)/w
    if abs((w/h)-(13.333/7.5))>0.03*(13.333/7.5): return False
    A="{http://schemas.openxmlformats.org/drawingml/2006/main}"
    def scale_el(root):
        for el in root.iter():
            tag=el.tag
            if not isinstance(tag,str): continue
            if tag in (A+"off",A+"chOff"):
                for a in ("x","y"):
                    if el.get(a) is not None: el.set(a,str(int(round(int(el.get(a))*f))))
            elif tag in (A+"ext",A+"chExt") and el.get("cx") is not None:
                for a in ("cx","cy"): el.set(a,str(int(round(int(el.get(a))*f))))
            elif tag in (A+"rPr",A+"defRPr",A+"endParaRPr") and el.get("sz"):
                el.set("sz",str(max(600,int(round(int(el.get("sz"))*f)))))
            elif tag==A+"bodyPr":
                for a in ("lIns","tIns","rIns","bIns"):
                    if el.get(a) is not None: el.set(a,str(int(round(int(el.get(a))*f))))
            elif tag in (A+"gridCol",) and el.get("w"): el.set("w",str(int(round(int(el.get("w"))*f))))
            elif tag==A+"tr" and el.get("h"): el.set("h",str(int(round(int(el.get("h"))*f))))
    parts=[s.part for s in p.slides]+[l.part for l in p.slide_layouts]+[m.part for m in p.slide_masters]
    for pt in parts: scale_el(pt._element)
    p.slide_width=Inches(13.333); p.slide_height=Inches(7.5)
    return True

def new_prs():
    """A blank 13.333 x 7.5 deck, or the client's own master when KIT_TEMPLATE names a file of that size (its slides removed, its
    masters, layouts, theme and logo kept) with the client's palette and font from KIT_THEME."""
    import os, json
    KEPT.clear()
    t=os.environ.get("KIT_TEMPLATE")
    th=os.environ.get("KIT_THEME")
    if th:
        try: set_theme(**json.loads(th))
        except Exception as _e: SKIPPED.append(repr(_e)[:200])
    if t and os.path.isfile(t):
        try:
            p=Presentation(t)
            try: scale_to_kit(p)
            except Exception as _e: SKIPPED.append("scale "+repr(_e)[:200])
            if abs(p.slide_width-Inches(13.333))<Inches(0.3) and abs(p.slide_height-Inches(7.5))<Inches(0.3):
                lst=p.slides._sldIdLst
                _keep_template_ends(p)
                for sid in list(lst):
                    if sid in KEPT.get("ids",[]): continue
                    p.part.drop_rel(sid.rId); lst.remove(sid)
                global MASTER
                MASTER=True
                try: strip_template_text(p)
                except Exception as _e: SKIPPED.append(repr(_e)[:200])
                return p
        except Exception as _e:
            import traceback as _tb, sys as _sys
            SKIPPED.append(repr(_e)[:200])
            print("kit: the client template could not be opened, the default design is used: "+_tb.format_exc()[-600:], file=_sys.stderr)
    p=Presentation(); p.slide_width=Inches(13.333); p.slide_height=Inches(7.5); return p

KEPT: dict = {}


def _slide_text_shapes(sl):
    return [sh for sh in sl.shapes if sh.has_text_frame and sh.text_frame.text.strip()]


def _keep_template_ends(p):
    """The template's own first and last slides are the client's cover and closing: they stay as slides (pictures, logo, shapes and all)
    and only their text is replaced. Every other template slide is dropped. (Hamza, 9 Dec: 'you could have just taken that whole thing and
    copy-pasted it'.)"""
    KEPT.clear()
    slides=list(p.slides)
    if not slides: return
    lst=p.slides._sldIdLst
    ids=[]
    KEPT["cover"]=slides[0]; ids.append(lst[0])
    if len(slides)>=2:
        last=slides[-1]
        words=sum(len(sh.text_frame.text.split()) for sh in _slide_text_shapes(last))
        if words<=60 or re.search(r"(?i)closing|thank|end|contact|back", last.slide_layout.name or ""):
            KEPT["closing"]=last; ids.append(lst[-1])
    KEPT["ids"]=ids
    from pptx.opc.packuri import PackURI
    for j,key in enumerate(("cover","closing")):          # new slides are named slideN+1: a kept slide must not collide with them (duplicate zip entries)
        sl=KEPT.get(key)
        if sl is not None: sl.part.partname=PackURI(f"/ppt/slides/slide{9001+j}.xml")
    for key,sl in (("cover",KEPT.get("cover")),("closing",KEPT.get("closing"))):
        if sl is not None: sl._element.cSld.set("name","ov_"+key)

def _set_texts(sl, title, subtitle=None):
    """Replace the words on a kept template slide: title and subtitle in the template's own text shapes, every other text cleared."""
    sh=_slide_text_shapes(sl)
    def size(s):
        sz=[r.font.size.pt for pa in s.text_frame.paragraphs for r in pa.runs if r.font.size]
        return max(sz) if sz else 0
    ttl=[s for s in sh if s.is_placeholder and _ph_kind(s) in ("TITLE","CENTER_TITLE")]
    ttl=ttl[0] if ttl else (max(sh,key=lambda s:(size(s), s.width*s.height)) if sh else None)
    rest=[s for s in sh if s is not ttl]
    sub=[s for s in rest if s.is_placeholder and _ph_kind(s)=="SUBTITLE"] or rest[:1]
    def put(s,t):
        tf=s.text_frame; r0=None
        for pa in tf.paragraphs:
            for r in pa.runs:
                if r0 is None: r0=r
                else: r.text=""
        if r0 is not None:
            r0.text=str(t)
            for pa in tf.paragraphs[1:]: pa._p.getparent().remove(pa._p)
        else: tf.text=str(t)
    if ttl is not None: put(ttl,title)
    for s in rest:
        if subtitle and s is (sub[0] if sub else None): put(s,subtitle)
        else: put(s,"")
    for s in list(sl.placeholders):                          # no empty 'Click to add' boxes on the kept slide
        if s.has_text_frame and not s.text_frame.text.strip() and "PICTURE" not in str(s.placeholder_format.type):
            s._element.getparent().remove(s._element)
    return ttl

def finalize(prs):
    """At save: the kept closing slide, its text replaced, moves to the end of the deck. A chart the
    script drew with python-pptx itself gets the axis ids Office accepts, as the kit's own charts do."""
    every_chart(prs)
    cv=KEPT.get("cover")
    if cv is not None and not KEPT.get("cover_used"):         # nobody drew a cover: the template's own cover must not ship with its words
        try:
            lst=prs.slides._sldIdLst
            for sid in list(lst):
                if prs.part.related_part(sid.rId) is cv.part:
                    prs.part.drop_rel(sid.rId); lst.remove(sid); break
        except Exception as _e: SKIPPED.append(repr(_e)[:200])
    cl=KEPT.get("closing")
    if cl is None: return
    try:
        _set_texts(cl,"Thank you")
        lst=prs.slides._sldIdLst
        for sid in list(lst):
            if prs.part.related_part(sid.rId) is cl.part:
                lst.remove(sid); lst.append(sid); break
    except Exception as _e: SKIPPED.append(repr(_e)[:200])

def strip_template_text(p):
    """The template's own words are not the client's look: a text box on a layout or the master that is not a placeholder (a
    'Strictly confidential' header, a course title) is removed. Logos and pictures, shapes without text, placeholders, and
    slide-number or date fields stay (MADS ds4: the template's topic text printed on every slide)."""
    n=0
    for part in list(p.slide_masters)+list(p.slide_layouts):
        for sh in list(part.shapes):
            if sh.is_placeholder or not sh.has_text_frame: continue
            if not sh.text_frame.text.strip(): continue
            xml=etree.tostring(sh._element).decode()
            if 'type="slidenum"' in xml or 'type="datetime' in xml or 'type="sldNum"' in xml: continue
            sh._element.getparent().remove(sh._element); n+=1
    return n

def _blank(prs):
    """The layout with the fewest placeholders (the plain blank one in the default deck, the client's emptiest in a master)."""
    ls=list(prs.slide_layouts)
    named=[l for l in ls if "blank" in (l.name or "").lower()]
    return named[0] if named else min(ls, key=lambda l: len(l.placeholders))

def _runs(par, content, size, color, bold):
    if isinstance(content,str): content=[(content,bold)]
    for item in content:
        t=item[0]; b=item[1] if len(item)>1 else bold
        c=item[2] if len(item)>2 else color
        r=par.add_run(); r.text=t; f=r.font; f.size=Pt(size); f.bold=b; f.name=FONT; f.color.rgb=c

def _enum(cls, v, default):
    """An enum member from itself, a name or a word ('middle' -> MIDDLE, 'center' -> CENTER); the default otherwise."""
    if v is None or isinstance(v, cls):
        return v if v is not None else default
    k = str(getattr(v, "name", v)).strip().upper().replace(" ", "_")
    k = {"CENTRE": "CENTER", "MID": "MIDDLE"}.get(k, k)
    return getattr(cls, k, default)


def tb(slide,x,y,w,h,paras,size=14,color=NAVY,bold=False,align=PP_ALIGN.LEFT,anchor=MSO_ANCHOR.TOP,
       fill=None,bullet=False,space=4,margin=0.05,line=None,**_ignored):
    anchor=_enum(MSO_ANCHOR,anchor,MSO_ANCHOR.TOP); align=_enum(PP_ALIGN,align,PP_ALIGN.LEFT)   # 'middle', 'center' as words are fine
    s=slide.shapes.add_textbox(Inches(x),Inches(y),Inches(w),Inches(h))
    if fill is not None:
        s.fill.solid(); s.fill.fore_color.rgb=fill
    if line is not None:
        s.line.color.rgb=line; s.line.width=Pt(1)
    tf=s.text_frame; tf.word_wrap=True; tf.vertical_anchor=anchor
    tf.margin_left=tf.margin_right=Inches(margin+0.03); tf.margin_top=tf.margin_bottom=Inches(margin)
    if isinstance(paras,(str,)) : paras=[paras]
    for i,pc in enumerate(paras):
        par=tf.paragraphs[0] if i==0 else tf.add_paragraph()
        par.alignment=align; par.space_after=Pt(space)
        _runs(par,pc,size,color,bold)
        if bullet:
            pPr=par._p.get_or_add_pPr(); pPr.set('marL','228600'); pPr.set('indent','-228600')
            bu=etree.SubElement(pPr,qn('a:buChar')); bu.set('char','•')
    return s

def rect(slide,x,y,w,h,fill,line=None):
    s=slide.shapes.add_shape(MSO_SHAPE.RECTANGLE,Inches(x),Inches(y),Inches(w),Inches(h))
    s.fill.solid(); s.fill.fore_color.rgb=fill
    if line is None: s.line.fill.background()
    else: s.line.color.rgb=line
    s.shadow.inherit=False
    return s

def _ph_kind(ph):
    try: return str(ph.placeholder_format.type).split(".")[-1].split(" ")[0].upper()
    except Exception: return ""

def layout_catalogue(prs):
    """name, placeholders (idx, type, x, y, w, h in inches) of every layout of the open master: what the writer may rely on."""
    out=[]
    for l in prs.slide_layouts:
        out.append({"name":l.name,"placeholders":[{"idx":p.placeholder_format.idx,"type":_ph_kind(p),
            "box":[round(Emu(p.left).inches,2),round(Emu(p.top).inches,2),round(Emu(p.width).inches,2),round(Emu(p.height).inches,2)]}
            for p in l.placeholders if p.left is not None]})
    return out

def _pick_layout(prs, want_cover=False):
    ls=list(prs.slide_layouts)
    def kinds(l): return [_ph_kind(p) for p in l.placeholders]
    if want_cover:
        c=[l for l in ls if any(k in ("CENTER_TITLE",) for k in kinds(l))] or [l for l in ls if re.search(r"(?i)cover|title slide|^title$", l.name or "")]
        if c: return c[0]
    skip=r"(?i)cover|section|divider|closing|thank|hidden|draft|disclaimer|agenda|quote|picture|kpi|legal"
    t=[l for l in ls if any(k in ("TITLE","CENTER_TITLE") for k in kinds(l)) and not re.search(skip, l.name or "")]
    # a real content layout: title plus a body or object placeholder, named like title+text/content; never a hidden/draft one
    good=[l for l in t if any(k in ("OBJECT","BODY") for k in kinds(l))]
    named=[l for l in good if re.search(r"(?i)title.{0,3}(and|\+|_)?.{0,3}(text|content|body)", l.name or "")]
    if named: return named[0]
    only=[l for l in t if re.search(r"(?i)title only", l.name or "")]
    if only: return only[0]
    if good: return min(good, key=lambda l: len(l.placeholders))
    if t: return min(t, key=lambda l: len(l.placeholders))
    return _blank(prs)

def _fill_master_slide(prs, layout, title, subtitle=None):
    sl=prs.slides.add_slide(layout)
    for ph in list(sl.placeholders):
        k=_ph_kind(ph)
        if k in ("TITLE","CENTER_TITLE"):
            ph.text_frame.text=str(title)
            try:                                              # a long title shrinks to fit its box, never runs off the page
                from pptx.enum.text import MSO_AUTO_SIZE
                ph.text_frame.word_wrap=True
                ph.text_frame.auto_size=MSO_AUTO_SIZE.TEXT_TO_FIT_SHAPE
                n_=len(str(title))
                if n_>70 and k=="TITLE":
                    for r_ in ph.text_frame.paragraphs[0].runs: r_.font.size=Pt(22 if n_<=110 else 18 if n_<=150 else 15)
            except Exception as _e: SKIPPED.append(repr(_e)[:200])
        elif k=="SUBTITLE" and subtitle is not None:
            ph.text_frame.text=str(subtitle)
        else:
            ph._element.getparent().remove(ph._element)      # no empty 'Click to add text' boxes
    return sl

def frame(prs,title,source,page,total):
    if MASTER:
        sl=_fill_master_slide(prs,_pick_layout(prs),title)
        if sl.shapes.title is None:                          # a slide-based template (all layouts Blank): the title is drawn in the template's font and colour
            tb(sl,0.5,0.28,12.33,1.0,title,size=24,bold=True,anchor=MSO_ANCHOR.MIDDLE)
        tb(sl,0.5,6.88,11.6,0.5,source,size=10,color=GREY,anchor=MSO_ANCHOR.TOP)
        return sl
    sl=prs.slides.add_slide(_blank(prs))
    tb(sl,0.5,0.28,12.33,1.0,title,size=22,bold=True,anchor=MSO_ANCHOR.MIDDLE)
    tb(sl,0.5,6.88,11.6,0.5,source,size=10,color=GREY,anchor=MSO_ANCHOR.TOP)
    tb(sl,12.1,6.95,0.8,0.3,f"{page}",size=10,color=GREY,align=PP_ALIGN.RIGHT)
    return sl

def sowhat(sl,text,y=6.12,h=0.68):
    text = re.sub(r"(?i)^\s*so what\s*[:\-]?\s*", "", str(text))      # the bar prints the label itself
    lab=ACC
    try:                                                   # the label takes the accent only when it reads on the bar's fill (template palettes can fail it)
        a,b=sorted((_lum(str(ACC)),_lum(str(LG))),reverse=True)
        if (a+0.05)/(b+0.05)<4.5: lab=NAVY
    except Exception as _e: SKIPPED.append(repr(_e)[:200])
    tb(sl,0.55,y,12.2,h,[[("So what: ",True,lab),(text,True,NAVY)]],size=14,fill=LG,anchor=MSO_ANCHOR.MIDDLE)

def table(sl,x,y,w,colw,rows,rowh=0.4,size=14,hl=None,fmt=None,header=True,align_right_from=None):
    """rows: list of lists of str. hl: set of row indexes highlighted. fmt: {(r,c):dict(fill,bold,color)}"""
    nr=len(rows); nc=len(rows[0])
    gs=sl.shapes.add_table(nr,nc,Inches(x),Inches(y),Inches(w),Inches(rowh*nr))
    t=gs.table
    tblPr=gs._element.graphic.graphicData.tbl.tblPr
    tblPr.set('firstRow','0'); tblPr.set('bandRow','0')
    sid=tblPr.find(qn('a:tableStyleId'))
    if sid is not None: sid.text='{2D5ABB26-0587-4C30-8999-92F81FD0307C}'
    tot=sum(colw)
    for i,cw in enumerate(colw): t.columns[i].width=Inches(w*cw/tot)
    figs=set()                         # no align_right_from: a column of figures is right-aligned (P41), words left
    if align_right_from is None:
        try:
            from engines.forge.table_check import Grid
            body=[[str(v) for v in r] for r in rows[1 if header else 0:]]
            figs=set(Grid([f"c{j}" for j in range(nc)],body).numeric_cols()) if body else set()
        except Exception as _e: SKIPPED.append(repr(_e)[:200])
    for r in range(nr):
        t.rows[r].height=Inches(rowh)
        for c in range(nc):
            cell=t.cell(r,c); cell.margin_left=cell.margin_right=Inches(0.08)
            cell.margin_top=cell.margin_bottom=Inches(0.03); cell.vertical_anchor=MSO_ANCHOR.MIDDLE
            val=rows[r][c]; f=(fmt or {}).get((r,c),{})
            isH=header and r==0
            if isH: fill=NAVY; col=WHITE; b=True
            elif hl and r in hl: fill=RGBColor(0xFB,0xE9,0xD6); col=NAVY; b=True
            else: fill=WHITE if r%2 else LG; col=NAVY; b=False
            fill=f.get('fill',fill); col=f.get('color',col); b=f.get('bold',b)
            cell.fill.solid(); cell.fill.fore_color.rgb=fill
            tf=cell.text_frame; tf.word_wrap=True
            par=tf.paragraphs[0]
            if (align_right_from is not None and c>=align_right_from) or c in figs: par.alignment=PP_ALIGN.RIGHT
            _runs(par,val,size,col,b)
    return gs

def _chart_impl(sl,x,y,w,h,cats,series,colors=None,fmt='0.0',stacked=False,horizontal=False,title=None,
          legend=False,maxv=None,point_colors=None,gap=60,fsize=12,labels=True):
    cats=list(cats); series=[(n,list(v)) for n,v in series]          # both are read more than once
    cd=CategoryChartData(); cd.categories=cats
    for n,v in series: cd.add_series(n,v)
    if horizontal: ct=XL_CHART_TYPE.BAR_STACKED if stacked else XL_CHART_TYPE.BAR_CLUSTERED
    else: ct=XL_CHART_TYPE.COLUMN_STACKED if stacked else XL_CHART_TYPE.COLUMN_CLUSTERED
    gf=sl.shapes.add_chart(ct,Inches(x),Inches(y),Inches(w),Inches(h),cd); ch=gf.chart; positive_axis_ids(ch)
    ch.font.size=Pt(fsize); ch.font.name=FONT; ch.font.color.rgb=NAVY
    if title:
        ch.has_title=True; ch.chart_title.text_frame.text=title
        r=ch.chart_title.text_frame.paragraphs[0].runs[0]; r.font.size=Pt(13); r.font.bold=True; r.font.color.rgb=NAVY
    else: ch.has_title=False
    ch.has_legend=legend
    if legend:
        ch.legend.position=XL_LEGEND_POSITION.BOTTOM; ch.legend.include_in_layout=False; ch.legend.font.size=Pt(fsize)
    va=ch.value_axis; va.visible=False; va.has_major_gridlines=False
    if maxv: va.maximum_scale=maxv
    if any(v is not None and v < 0 for _, vs in series for v in vs): ch.category_axis.tick_label_position = XL_TICK_LABEL_POSITION.LOW
    else: va.minimum_scale=0
    ca=ch.category_axis; ca.tick_labels.font.size=Pt(fsize); ca.format.line.color.rgb=MG
    try:                                           # every category is named: never let the renderer skip every second label
        ax=ca._element
        for tag in ("c:tickLblSkip","c:tickMarkSkip"):
            for old in ax.findall(qn(tag)): ax.remove(old)
        skip=etree.SubElement(ax, qn("c:tickLblSkip")); skip.set("val","1")
        nol=ax.find(qn("c:noMultiLvlLbl"))
        if nol is not None: nol.addprevious(skip)
        if len(cats)>6 and not horizontal:
            ca.tick_labels.font.size=Pt(max(8,fsize-2 if len(cats)<=10 else fsize-3))
    except Exception as _e: SKIPPED.append(repr(_e)[:200])
    ca.has_major_gridlines=False
    pl=ch.plots[0]; pl.gap_width=gap
    if stacked: pl.overlap=100
    for i,s in enumerate(pl.series):
        s.format.fill.solid(); s.format.fill.fore_color.rgb=(colors[i] if colors else NAVY)
        if labels:
            s.data_labels.show_value=True; s.data_labels.number_format=(f"{fmt};-{fmt};;" if stacked else fmt); s.data_labels.number_format_is_linked=False   # a stacked zero shows no label
            s.data_labels.font.size=Pt(fsize); s.data_labels.font.bold=True
            if not stacked: s.data_labels.position=XL_LABEL_POSITION.OUTSIDE_END
            else:
                s.data_labels.font.color.rgb=WHITE
        if point_colors and i==0:
            for j,c in enumerate(point_colors):
                pt=s.points[j]; pt.format.fill.solid(); pt.format.fill.fore_color.rgb=c
    return ch

def wordcount(sl):
    n=0
    for sh in sl.shapes:
        if sh.has_text_frame: n+=len(sh.text_frame.text.split())
        if sh.has_table:
            for r in sh.table.rows:
                for c in r.cells: n+=len(c.text_frame.text.split())
    return n

def audit(prs,skip=(0,)):
    bad=[]
    for i,sl in enumerate(prs.slides):
        txt=[]
        for sh in sl.shapes:
            if sh.has_text_frame: txt.append(sh.text_frame.text)
            if sh.has_table:
                for r in sh.table.rows:
                    for c in r.cells: txt.append(c.text_frame.text)
        t=' '.join(txt)
        if '—' in t: bad.append((i+1,'emdash'))
        for w in re.findall(r"\b[A-Z]{4,}\b",t): bad.append((i+1,'caps '+w))
        print(i+1,'words',wordcount(sl))
    print('issues',bad)


# ------------------------------------------------------------------ theme
def set_theme(primary=None, accent=None, font=None, light=None):
    """Client colours as hex strings ('1B2A4A'); anything not given keeps the default."""
    global NAVY, ACC, FONT, LG
    h = lambda s: RGBColor.from_string(s.lstrip('#').upper())
    if primary: NAVY = h(primary)
    if accent: ACC = h(accent)
    if light: LG = h(light)
    if font: FONT = font


def _pal(n):
    base = [NAVY, ACC, BLUEG, RGBColor(0x2F, 0x6F, 0x8F), RGBColor(0x7A, 0x9E, 0x7E), MG]
    return [base[i % len(base)] for i in range(n)]


# ------------------------------------------------------------------ more charts
def chart(*a, **k):
    USAGE["charts"].append("bar/column"); return _chart_impl(*a, **k)

def line_chart(sl, x, y, w, h, cats, series, colors=None, fmt='0.0', title=None, legend=True, fsize=12, labels=True,
               minv=None, maxv=None):
    """Lines with markers; series = [(name, [values])]. Last point of each line is labelled."""
    cd = CategoryChartData(); cd.categories = cats
    for n, v in series: cd.add_series(n, v)
    gf = sl.shapes.add_chart(XL_CHART_TYPE.LINE_MARKERS, Inches(x), Inches(y), Inches(w), Inches(h), cd); ch = gf.chart; positive_axis_ids(ch)
    ch.font.size = Pt(fsize); ch.font.name = FONT; ch.font.color.rgb = NAVY
    ch.has_title = bool(title)
    if title:
        ch.chart_title.text_frame.text = title
        r = ch.chart_title.text_frame.paragraphs[0].runs[0]; r.font.size = Pt(13); r.font.bold = True; r.font.color.rgb = NAVY
    ch.has_legend = legend and len(series) > 1
    if ch.has_legend:
        ch.legend.position = XL_LEGEND_POSITION.BOTTOM; ch.legend.include_in_layout = False; ch.legend.font.size = Pt(fsize)
    va = ch.value_axis; va.has_major_gridlines = True; va.major_gridlines.format.line.color.rgb = LG
    va.format.line.fill.background(); va.tick_labels.font.size = Pt(fsize - 1)
    if minv is not None: va.minimum_scale = minv
    if maxv is not None: va.maximum_scale = maxv
    ch.category_axis.tick_labels.font.size = Pt(fsize); ch.category_axis.format.line.color.rgb = MG
    cols = colors or _pal(len(series))
    for i, s in enumerate(ch.plots[0].series):
        s.format.line.color.rgb = cols[i]; s.format.line.width = Pt(2.5); s.smooth = False
        s.marker.format.fill.solid(); s.marker.format.fill.fore_color.rgb = cols[i]; s.marker.size = 7
        if labels:
            s.data_labels.show_value = True; s.data_labels.number_format = fmt; s.data_labels.number_format_is_linked = False
            s.data_labels.font.size = Pt(fsize - 1); s.data_labels.position = XL_LABEL_POSITION.ABOVE
    return ch


def _hide_series(s):
    s.format.fill.background(); s.format.line.fill.background()
    s.data_labels.show_value = False


def waterfall(sl, x, y, w, h, steps, fmt='0.0', fsize=12, up=None, down=None, total=None):
    """steps = [(label, value, kind)] with kind 'start'|'delta'|'end'. A start/end bar is a total; a delta floats on the
    running total (green up, orange down by default). Labels sit on the bars."""
    up = up or RGBColor(0x4E, 0x8F, 0x5E); down = down or ACC; total = total or NAVY
    cats, bars = [], []                                     # of each bar: its row, its figure, where it starts and ends
    run, steps = 0.0, list(steps); tiny = len(steps) * math.ulp(sum(abs(float(v)) for _, v, kind in steps if kind != 'end'))
    drawn = lambda x: x if abs(float(x)) > tiny else 0      # 0.3 - 0.1 - 0.2 leaves 0.00000000000000003, the computer's own rounding
    for lab, v, kind in steps:
        cats.append(lab)
        if kind in ('start', 'end'):
            run = v if kind == 'start' else run
            bars.append(('Total', drawn(run), min(0, drawn(run)), max(0, drawn(run))))
        else:
            bars.append(('Increase' if v >= 0 else 'Decrease', v, drawn(min(run, run + v)), drawn(max(run, run + v)))); run += v
    names = ('Total', 'Increase', 'Decrease')
    rows = [('base', [lo if lo > 0 else hi if hi < 0 else 0 for _, _, lo, hi in bars])]
    rows += [(n, [(0 if k != n else abs(v) if lo >= 0 else max(0, hi)) or None for k, v, lo, hi in bars]) for n in names]
    if any(lo < 0 for *_, lo, _ in bars):                   # what hangs under zero, the part of a bar that crosses it too
        rows += [(n + ' below zero', [(0 if k != n else -abs(v) if hi <= 0 else min(0, lo)) or None for k, v, lo, hi in bars]) for n in names]
    cd = CategoryChartData(); cd.categories = cats
    for n, d in rows: cd.add_series(n, d)
    gf = sl.shapes.add_chart(XL_CHART_TYPE.COLUMN_STACKED, Inches(x), Inches(y), Inches(w), Inches(h), cd); ch = gf.chart; positive_axis_ids(ch)
    ch.font.size = Pt(fsize); ch.font.name = FONT; ch.font.color.rgb = NAVY; ch.has_title = False; ch.has_legend = False
    ch.value_axis.visible = False; ch.value_axis.has_major_gridlines = False
    if len(rows) == 4: ch.value_axis.minimum_scale = 0
    else: ch.category_axis.tick_label_position = XL_TICK_LABEL_POSITION.LOW          # the names under the bars, not on them
    ch.category_axis.tick_labels.font.size = Pt(fsize - 1); ch.category_axis.format.line.color.rgb = MG
    pl = ch.plots[0]; pl.gap_width = 40; pl.overlap = 100
    for s, c in zip(pl.series, (None, total, up, down, total, up, down)):
        if c is None:
            _hide_series(s); continue
        s.format.fill.solid(); s.format.fill.fore_color.rgb = c
    # label each visible bar once, from its real value (a zero point gets no label)
    for j, (_, v, _, _) in enumerate(bars):
        si = max(range(1, len(rows)), key=lambda i: abs(rows[i][1][j] or 0))       # on the longer part of a bar that crosses zero
        if not rows[si][1][j]: continue
        dl = pl.series[si].points[j].data_label; dl.has_text_frame = True
        dl.text_frame.text = (format(v, ',.1f') if fmt == '0.0' else str(round(v, 2))).replace('-', '\u2212')
        r = dl.text_frame.paragraphs[0].runs[0]; r.font.size = Pt(fsize); r.font.bold = True; r.font.color.rgb = WHITE
        dl.position = XL_LABEL_POSITION.CENTER
    return ch


def football_field(sl, x, y, w, h, rows, mark=None, fmt='$0', fsize=12):
    """Valuation ranges. rows = [(method, low, high)], mark = current price (drawn as a dashed line with its label).
    Bars are floating (hidden base + range); low and high are written at the bar ends."""
    cats = [r[0] for r in rows][::-1]; lows = [r[1] for r in rows][::-1]; spans = [r[2] - r[1] for r in rows][::-1]
    cd = CategoryChartData(); cd.categories = cats
    cd.add_series('low', lows); cd.add_series('range', spans)
    gf = sl.shapes.add_chart(XL_CHART_TYPE.BAR_STACKED, Inches(x), Inches(y), Inches(w), Inches(h), cd); ch = gf.chart; positive_axis_ids(ch)
    ch.font.size = Pt(fsize); ch.font.name = FONT; ch.font.color.rgb = NAVY; ch.has_legend = False; ch.has_title = False
    lo = min(r[1] for r in rows); hi = max(r[2] for r in rows); pad = (hi - lo) * 0.12
    va = ch.value_axis; va.minimum_scale = max(0, lo - pad); va.maximum_scale = hi + pad
    va.has_major_gridlines = True; va.major_gridlines.format.line.color.rgb = LG
    va.tick_labels.font.size = Pt(fsize - 1); va.tick_labels.number_format = fmt; va.tick_labels.number_format_is_linked = False
    ch.category_axis.tick_labels.font.size = Pt(fsize); ch.category_axis.format.line.color.rgb = MG
    pl = ch.plots[0]; pl.gap_width = 55; pl.overlap = 100
    _hide_series(pl.series[0])
    s = pl.series[1]; s.format.fill.solid(); s.format.fill.fore_color.rgb = NAVY
    for j, (m, a, b) in enumerate(rows[::-1]):
        dl = s.points[j].data_label; dl.has_text_frame = True
        dec = 0 if hi >= 100 else (1 if hi >= 20 else 2)               # 6.26 - 7.98 must not read "6 - 8", nor "6 - 6"
        while dec < 4 and f"{a:,.{dec}f}" == f"{b:,.{dec}f}" and a != b:
            dec += 1
        dl.text_frame.text = f"{a:,.{dec}f}" if a == b else f"{a:,.{dec}f} - {b:,.{dec}f}"; r = dl.text_frame.paragraphs[0].runs[0]
        r.font.size = Pt(fsize); r.font.bold = True; r.font.color.rgb = WHITE; dl.position = XL_LABEL_POSITION.CENTER
    if mark is not None:   # plot area is inset ~8% each side by PowerPoint; the line is a guide, the label states the value
        span = (hi + pad) - max(0, lo - pad)
        px = x + w * 0.2 + (w * 0.74) * (mark - max(0, lo - pad)) / span
        ln = sl.shapes.add_connector(1, Inches(px), Inches(y + 0.1), Inches(px), Inches(y + h - 0.45))
        ln.line.color.rgb = ACC; ln.line.width = Pt(2); ln.line.dash_style = 4
        tb(sl, px - 1.0, y - 0.28, 2.0, 0.3, f"Current {mark:,.2f}", size=fsize - 1, color=ACC, bold=True, align=PP_ALIGN.CENTER)
    return ch


# ------------------------------------------------------------------ blocks
def kpi_cards(sl, x, y, w, items, h=1.15, gap=0.15):
    """items = [(big_number, label, optional_note)] laid out in a row of cards: the number first, then what it is."""
    n = len(items); cw = (w - gap * (n - 1)) / n
    for i, it in enumerate(items):
        cx = x + i * (cw + gap)
        rect(sl, cx, y, cw, h, LG); rect(sl, cx, y, 0.06, h, ACC)
        tb(sl, cx + 0.12, y + 0.04, cw - 0.2, 0.55, str(it[0]), size=26, bold=True, color=NAVY, anchor=MSO_ANCHOR.MIDDLE)
        tb(sl, cx + 0.12, y + 0.58, cw - 0.2, h - 0.6, [it[1]] + ([[(it[2], False, GREY)]] if len(it) > 2 and it[2] else []),
           size=11, color=GREY, space=0)


def badge(sl, x, y, d, text="", fill=None, color=None, size=12):
    """A round marker with a short glyph or initials (a step number, a company monogram when no logo file exists)."""
    s = sl.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x), Inches(y), Inches(d), Inches(d))
    s.fill.solid(); s.fill.fore_color.rgb = fill or NAVY; s.line.fill.background(); s.shadow.inherit = False
    tf = s.text_frame; tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE; p = tf.paragraphs[0]; p.alignment = PP_ALIGN.CENTER
    _runs(p, text, size, color or WHITE, True)
    return s


def picture(sl, path, x, y, w=None, h=None):
    """A logo or image file; a missing file is skipped, never an error."""
    import os
    if path and os.path.isfile(path):
        kw = {k: Inches(v) for k, v in (('width', w), ('height', h)) if v}
        pic = sl.shapes.add_picture(path, Inches(x), Inches(y), **kw)
        pic.name = "ov_Logo"          # the only picture a generated deck may carry (a logo the user supplied)
        return pic
    return None


def chevrons(sl, x, y, w, steps, h=0.85, size=12):
    """steps = [(heading, detail)]: a left-to-right process row, heading on the arrow, detail under it."""
    _drawn(sl, "process")
    n = len(steps); cw = w / n
    for i, st in enumerate(steps):
        s = sl.shapes.add_shape(MSO_SHAPE.CHEVRON if i else MSO_SHAPE.PENTAGON, Inches(x + i * cw), Inches(y), Inches(cw + 0.12), Inches(h))
        s.fill.solid(); s.fill.fore_color.rgb = NAVY if i % 2 == 0 else BLUEG; s.line.fill.background(); s.shadow.inherit = False
        tf = s.text_frame; tf.word_wrap = True; tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        tf.margin_left = Inches(0.3 if i else 0.12); tf.margin_right = Inches(0.25)
        fs = size
        usable_pt = max(10.0, (cw + 0.12 - (0.55 if i else 0.37)) * 72)
        while fs > 9 and (-(-len(str(st[0])) // max(4, int(usable_pt / (0.52 * fs))))) * fs * 1.2 / 72 > h - 0.1:
            fs -= 1                                        # the heading must fit its arrow: shrink before it clips
        _runs(tf.paragraphs[0], st[0], fs, WHITE, True)
        if len(st) > 1 and st[1]:
            tb(sl, x + i * cw, y + h + 0.08, cw - 0.1, 1.2, st[1], size=size - 1, color=NAVY)


import atexit as _atexit, json as _json, os as _os
def _page_of(sl):
    try:
        return list(sl.part.package.presentation_part.presentation.slides).index(sl) + 1
    except Exception:
        return 0


USAGE = {"library": [], "icons": [], "charts": [], "skill_asks": [], "drawn": []}


def _drawn(sl, kind):
    USAGE["drawn"].append({"page": _page_of(sl), "kind": kind})


class _Ctx:
    """The little the library placer needs from a render context: counters for text it had to cut."""
    def miss(self, *a, **k): pass
    def track(self, *a, **k): pass
    notes_top = None


def _tidy_placed(sl, before, box) -> bool:
    """After a library layout is drawn: False (so the caller removes it and walks on) when it spills out of its box by more than
    4% or covers under 35% of it; else every fill and line is recoloured to the deck palette by role, so a component keeps its
    shape but never its source colours (purple, green, beige on one page)."""
    import colorsys
    new = list(sl.shapes)[before:]
    if not new:
        return False
    x0 = min(sh.left for sh in new) / 914400; y0 = min(sh.top for sh in new) / 914400
    x1 = max(sh.left + sh.width for sh in new) / 914400; y1 = max(sh.top + sh.height for sh in new) / 914400
    bx, by, bw, bh = box
    pad = 0.04
    if x0 < bx - pad * bw or y0 < by - pad * bh or x1 > bx + bw * (1 + pad) or y1 > by + bh * (1 + pad):
        return False
    if (x1 - x0) * (y1 - y0) < 0.35 * bw * bh:
        return False
    A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"

    def role(hexv):
        r, g, b = (int(hexv[i:i + 2], 16) / 255 for i in (0, 2, 4))
        h, l, sat = colorsys.rgb_to_hls(r, g, b)
        if l > 0.9:
            return None                       # white and near-white stay
        if sat < 0.18:
            return LG if l > 0.75 else (MG if l > 0.55 else GREY)
        if l < 0.3:
            return NAVY
        if 0.05 < h < 0.14:
            return ACC                        # orange stays the accent
        return NAVY if l < 0.45 else BLUEG
    roles = {"accent1": NAVY, "accent2": ACC, "accent3": BLUEG, "accent4": MG, "accent5": GREY, "accent6": BLUEG, "tx2": NAVY, "bg2": LG, "bg1": WHITE, "lt1": WHITE, "tx1": NAVY, "dk1": NAVY, "lt2": LG, "dk2": NAVY}
    for sh in new:
        for el in list(sh._element.iter(A + "schemeClr")):      # the source deck's theme colours: fixed to the deck's palette
            c = roles.get(el.get("val"))
            if c is not None:
                el.tag = A + "srgbClr"
                el.set("val", str(c))
        for el in sh._element.iter(A + "srgbClr"):
            c = role(el.get("val", "000000"))
            if c is not None:
                el.set("val", str(c))
    _fix_text_contrast(new)
    return True


def _lum(hexv: str) -> float:
    def ch(v):
        v = int(v, 16) / 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * ch(hexv[0:2]) + 0.7152 * ch(hexv[2:4]) + 0.0722 * ch(hexv[4:6])


def _fix_text_contrast(shapes) -> None:
    """Text on a recoloured fill gets white or navy by WCAG contrast ratio against the fill BEHIND it: the shape's own, or else the
    topmost filled shape under its centre (detail text over a navy chevron). No placed component has dark text on navy."""
    A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
    from lxml import etree
    sps = [sh._element for sh in shapes]
    sps = [e for e in sps if e.tag == P + "sp"]
    boxes = []
    for e in sps:
        fill = e.find(f"{P}spPr/{A}solidFill/{A}srgbClr")
        off = e.find(f"{P}spPr/{A}xfrm/{A}off")
        ext = e.find(f"{P}spPr/{A}xfrm/{A}ext")
        box = (int(off.get("x")), int(off.get("y")), int(ext.get("cx")), int(ext.get("cy"))) if off is not None and ext is not None else None
        boxes.append((e, fill.get("val") if fill is not None else None, box))
    for i, (e, own, box) in enumerate(boxes):
        tx = e.find(f"{P}txBody")
        if tx is None or not "".join(tx.itertext()).strip():
            continue
        bg = own
        if bg is None and box is not None:
            cx, cy = box[0] + box[2] / 2, box[1] + box[3] / 2
            for e2, f2, b2 in reversed(boxes[:i]):          # earlier in z-order = underneath
                if f2 and b2 and b2[0] <= cx <= b2[0] + b2[2] and b2[1] <= cy <= b2[1] + b2[3]:
                    bg = f2
                    break
        if bg is None:
            continue
        lum = _lum(bg)
        white = 1.05 / (lum + 0.05)
        dark = (lum + 0.05) / (_lum(str(NAVY)) + 0.05)
        want = "FFFFFF" if white >= dark else str(NAVY)
        for rpr in list(tx.iter(A + "rPr")) + list(tx.iter(A + "endParaRPr")):
            for old_ in rpr.findall(A + "solidFill"):
                rpr.remove(old_)
            sf = etree.Element(A + "solidFill")
            etree.SubElement(sf, A + "srgbClr").set("val", want)
            rpr.insert(0, sf)             # the fill precedes the font elements in a:rPr


def library(sl, kind, items, box=(0.6, 1.5, 8.0, 4.5), tries=40):
    """Library layout for these items; when none fits, the same items shortened (heading to 3 words, detail to 9) are tried
    before giving up, so a strict slot size does not push the page back to hand-drawn shapes."""
    got = _library(sl, kind, items, box, tries)
    if got:
        return got
    short = [(" ".join(str(h).split()[:3]), " ".join(str(b or "").split()[:9])) for h, b in items]
    if short != [(str(h), str(b or "")) for h, b in items]:
        return _library(sl, kind, short, box, tries)
    return None


def _library(sl, kind, items, box=(0.6, 1.5, 8.0, 4.5), tries=40):
    """Draw a LIBRARY layout of this kind as native editable shapes, in the deck's colours: kind is a library category
    (cycle, process_flow, funnel, pyramid, venn, timeline, matrix, text ...), items = [(heading, detail)], box = (x, y, w, h)
    in inches. Walks the library's candidates for the kind and uses the first whose slots take these items; returns the
    library item id, or None when nothing fits (then draw it with the other helpers). Each use is counted in USAGE."""
    import os, sys
    try:
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        if root not in sys.path:
            sys.path.insert(0, root)
        from engines.forge import kb, library_pick as LP, component as CP
        units = [{"head": str(h), "value": "", "body": str(b or ""), "prov": None} for h, b in items]
        rows = list(kb.search(category=kind, scope="full_slide", limit=max(tries, 150)))
        try:                                    # the keyed slide index first: job, item count, no data slot; then the plain search
            from engines.forge import slide_index as SI
            job = {"process_flow": "process", "timeline_roadmap": "timeline", "matrix_framework": "matrix", "pyramid_funnel": "pyramid",
                   "venn_overlap": "venn", "text_layout": "text"}.get(kind, kind)
            keyed = []
            for r_ in (kb.location(), kb.builtin_root()):
                keyed += SI.lookup(r_, job, len(items), part=box[2] * box[3] < 30)[:7] if r_ else []
            seen_ = set(keyed)
            rows = [{"id": i} for i in keyed] + [r for r in rows if r["id"] not in seen_]
        except Exception as _e:
            SKIPPED.append(repr(_e)[:200])
        for row in rows:
            if row["id"] in LP.DENY:
                continue
            try:
                got = LP.fit(row["id"], units, box)
            except Exception:
                got = None
            if not got:
                continue
            slots = {str(k): v["text"] for k, v in got["slots"].items()}
            before = len(sl.shapes)
            try:
                if CP.place(sl, row["id"], box, slots, {}, _Ctx(), 1) and _tidy_placed(sl, before, box):
                    USAGE["library"].append({"page": _page_of(sl), "kind": kind, "item": row["id"], "title": row.get("title"), "n": len(items)})
                    return row["id"]
            except Exception as _e:             # one layout that cannot be drawn must not end the walk
                SKIPPED.append(repr(_e)[:200])
            for sh in list(sl.shapes)[before:]:
                sh._element.getparent().remove(sh._element)
    except Exception as _e:
        SKIPPED.append(repr(_e)[:200])   # the kit runs in the deck script, outside the app: kept, not logged
    return None


def _all_have_icons(meanings) -> bool:
    """True when the company skill's own concept table has an icon for EVERY meaning (the curated answers, not a fuzzy
    search), so a diagram's icons are all there and all fit."""
    import os, sys
    try:
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        if root not in sys.path:
            sys.path.insert(0, root)
        from engines.forge import company_skill as CS
        sk = CS.active() or CS.Skill(CS.build(None))
        return all((sk.icon(m) or {}).get("source") == "concepts" for m in meanings)
    except Exception:
        return False


def cycle(sl, x, y, w, h, steps, center=None, size=12):
    """steps = [(heading, detail)] drawn as a CIRCLE: numbered nodes round a ring with arrows from each to the next and the
    last back to the first, an optional centre label. Use for any loop (water cycle, flywheel, plan-do-check-act)."""
    import math
    if library(sl, "cycle", [(st[0], st[1] if len(st) > 1 else "") for st in steps], box=(x, y, w, h)):
        return                                    # a library cycle layout fitted: used as it is
    USAGE["cycle_used"] = True
    _drawn(sl, "cycle")
    n = len(steps)
    with_icons = _all_have_icons([st[0] for st in steps])        # all or none: a mixed set reads as an error
    # A closed ring of boxes, clockwise: the top row left to right, the bottom row right to left, an arrow from each box's
    # edge to the next box's edge and the last back to the first. Nodes never overlap by construction (water10b: a drawn
    # ellipse put six boxes on top of each other with the arrows hidden between them).
    top = math.ceil(n / 2); bot = n - top
    cols = max(top, 1)
    gap = 0.75
    nw = min(3.2, (w - gap * (cols - 1)) / cols)
    nh = min(1.25, max(0.8, (h - 1.0) / 2))
    ytop, ybot = y, y + h - nh
    pos = []
    for i in range(top):
        pos.append((x + i * (nw + gap) + nw / 2, ytop + nh / 2))
    x0 = x + (w - (bot * nw + gap * max(bot - 1, 0))) / 2 if bot < cols else x
    for j in range(bot):                                         # right to left
        pos.append((x0 + (bot - 1 - j) * (nw + gap) + nw / 2, ybot + nh / 2))

    def edge(cx, cy, tx, ty):
        dx, dy = tx - cx, ty - cy
        k = min((nw / 2) / abs(dx) if dx else 9e9, (nh / 2) / abs(dy) if dy else 9e9)
        return cx + dx * k, cy + dy * k
    for i in range(n):
        (ax, ay), (bx, by) = pos[i], pos[(i + 1) % n]
        x1, y1 = edge(ax, ay, bx, by); x2, y2 = edge(bx, by, ax, ay)
        ln = sl.shapes.add_connector(1, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
        ln.line.color.rgb = ACC; ln.line.width = Pt(2.5)
        etree.SubElement(ln.line._get_or_add_ln(), qn('a:tailEnd'), type='triangle')
    for i, st in enumerate(steps):
        px, py = pos[i]
        b = sl.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(px - nw / 2), Inches(py - nh / 2), Inches(nw), Inches(nh))
        b.fill.solid(); b.fill.fore_color.rgb = NAVY if i % 2 == 0 else BLUEG; b.line.fill.background(); b.shadow.inherit = False
        tf = b.text_frame; tf.word_wrap = True; tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        tf.margin_left = tf.margin_right = Inches(0.12)
        if with_icons and icon(sl, st[0], px - nw / 2 + 0.1, py - 0.22, 0.44, color=WHITE):
            tf.margin_left = Inches(0.62)
        _runs(tf.paragraphs[0], f"{i + 1}  {st[0]}", size + 1, WHITE, True); tf.paragraphs[0].alignment = PP_ALIGN.CENTER
        if len(st) > 1 and st[1]:
            p = tf.add_paragraph(); _runs(p, st[1], size - 1, WHITE, False); p.alignment = PP_ALIGN.CENTER
    if center and (ybot - ytop - nh) > 0.9:   # a centre label in the middle band, only when the rows leave room
        tb(sl, x + w / 2 - 1.2, ytop + nh + 0.15, 2.4, ybot - ytop - nh - 0.3, center, size=size + 2, bold=True, color=NAVY,
           align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)


def icon(sl, meaning, x, y, d=0.5, color=None):
    """Place the library icon for a meaning (the app's icon library, coloured like the deck) and return True; False when no
    icon honestly fits (then place none). Works only inside the app (the kit finds engines/forge/render from its folder)."""
    import os, sys
    try:
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        if root not in sys.path:
            sys.path.insert(0, root)
        from engines.forge import render as R
        name = R.icon_concept(meaning)
        dark = any(sh.width and sh.width > 12000000 and sh.height and sh.height > 6000000 for sh in sl.shapes)   # a full-bleed field
        if not name:
            return False
        from pptx.enum.dml import MSO_THEME_COLOR as TC
        want = str(color or (WHITE if dark else NAVY)).lstrip('#').upper()
        tc = TC.BACKGROUND_1 if want in ("FFFFFF", "FFF") else TC.ACCENT_1       # a native vector shape in a theme colour, never a picture
        shp = R.draw_icon(sl, name, x, y, d, tc, str(meaning))
        if shp is None:
            return False
        rgb = RGBColor.from_string(want)           # the deck's (template's) colour baked in as hex, whatever the theme slot says
        try:
            if shp.fill.type is not None:
                shp.fill.solid(); shp.fill.fore_color.rgb = rgb
        except Exception as _e:
            SKIPPED.append(repr(_e)[:200])
        try:
            if shp.line.fill.type is not None:
                shp.line.color.rgb = rgb
        except Exception as _e:
            SKIPPED.append(repr(_e)[:200])
        USAGE["icons"].append({"page": _page_of(sl), "meaning": str(meaning), "icon": name})
        return True
    except Exception:
        return False


def cover(prs, title, subtitle, footer="", logo=None, sections=None):
    if MASTER:
        cv=KEPT.get("cover")
        if cv is not None and not KEPT.get("cover_used"):
            try:
                _set_texts(cv,title,subtitle); KEPT["cover_used"]=True
                return cv
            except Exception as _e: SKIPPED.append(repr(_e)[:200])
        sl=_fill_master_slide(prs,_pick_layout(prs,True),title,subtitle)
        if footer: tb(sl,0.8,6.6,11.6,0.4,footer,size=11,color=GREY)
        return sl
    sl = prs.slides.add_slide(_blank(prs))
    rect(sl, 0, 0, 13.333, 7.5, NAVY); rect(sl, 0.8, 3.05, 1.6, 0.06, ACC)
    tb(sl, 0.8, 1.2, 11.6, 1.8, title, size=34, bold=True, color=WHITE, anchor=MSO_ANCHOR.BOTTOM)
    tb(sl, 0.8, 3.3, 11.6, 1.2, subtitle, size=18, color=RGBColor(0xDD, 0xE3, 0xEC))
    if footer: tb(sl, 0.8, 6.6, 11.6, 0.4, footer, size=11, color=RGBColor(0xB8, 0xC2, 0xD0))
    picture(sl, logo, 11.3, 0.6, h=0.7)
    if sections:                                  # "In this deck": the lower half carries the story, not empty navy
        tb(sl, 0.8, 4.55, 5, 0.35, "In this deck", size=13, bold=True, color=RGBColor(0xB8, 0xC2, 0xD0))
        rows = [str(x) for x in sections][:5]
        tb(sl, 0.8, 4.95, 11.6, 1.5, [f"{i + 1}  {x}" for i, x in enumerate(rows)], size=14, color=WHITE, space=5)
    return sl


def _soft_circle(sl, x, y, d, fill=None, alpha=0.16):
    """A translucent filled circle (the icon sits on it)."""
    sh = sl.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x), Inches(y), Inches(d), Inches(d))
    sh.fill.solid(); sh.fill.fore_color.rgb = fill or ACC; sh.line.fill.background()
    clr = sh.fill._xPr.find(qn("a:solidFill")).find(qn("a:srgbClr"))
    a = etree.SubElement(clr, qn("a:alpha")); a.set("val", str(int(alpha * 100000)))
    return sh


def icon_list(sl, x, y, w, h, items, size=13, head=None, meanings=None):
    """The default for a bullet page: one separated row per point, its icon in a translucent circle on the left and the
    text on the right (consulting style). items: str or (bold lead, body); meanings: optional icon words per row."""
    items = list(items)
    top = y
    if head:
        tb(sl, x, y, w, 0.35, [[(head, True, ACC)]], size=size + 1); top = y + 0.42
    n = max(1, len(items)); rh = (y + h - top) / n; d = min(0.62, max(0.4, rh - 0.2))
    for i, it in enumerate(items):
        ry = top + i * rh
        if i:
            rect(sl, x, ry, w, 0.012, MG)
        cx, cy = x + 0.05, ry + (rh - d) / 2
        _soft_circle(sl, cx, cy, d)
        words = (meanings[i] if meanings and i < len(meanings) else
                 " ".join(re.sub(r"[^\w ]", " ", str(it[0] if isinstance(it, (tuple, list)) else it)).split()[:6]))
        pad = d * 0.2
        placed = icon(sl, words, cx + pad, cy + pad, d - 2 * pad, color=ACC)
        if not placed:                                     # no honest icon for the phrase: try its content words, longest first
            for w_ in sorted({w for w in re.findall(r"[A-Za-z]{4,}", words)}, key=len, reverse=True)[:4]:
                if icon(sl, w_, cx + pad, cy + pad, d - 2 * pad, color=ACC):
                    placed = True
                    break
        if not placed:                                     # a plain dot, never a numeral that reads as an error
            _soft_circle(sl, cx + d * 0.36, cy + d * 0.36, d * 0.28, fill=ACC, alpha=0.9)
        runs = [[(str(it[0]), True, NAVY), (" " + str(it[1]), False, GREY)]] if isinstance(it, (tuple, list)) else [str(it)]
        tb(sl, x + d + 0.25, ry + 0.04, w - d - 0.3, rh - 0.08, runs, size=size, anchor=MSO_ANCHOR.MIDDLE)
    return True


def bullets(sl, x, y, w, h, items, size=13, head=None):
    """items: list of str or [(text, bold, color)...] runs; an optional bold head line sits above. Plain string points
    with room for a row each become an icon list (translucent icon circle left, text right, rows separated)."""
    items = list(items)
    rows = h - (0.42 if head else 0)
    if 2 <= len(items) <= 7 and rows / len(items) >= 0.62 and all(isinstance(i, (str, tuple)) for i in items):
        return icon_list(sl, x, y, w, h, items, size=size, head=head)
    out = ([[(head, True, ACC)]] if head else []) + items
    return tb(sl, x, y, w, h, out, size=size, bullet=True, space=5) if not head else \
        (tb(sl, x, y, w, 0.35, [[(head, True, ACC)]], size=size + 1), tb(sl, x, y + 0.38, w, h - 0.38, items, size=size, bullet=True, space=5))


# ------------------------------------------------------------------ lint
BAD_SOURCE = re.compile(r"(?i)\\bbrief\\b|research (?:file|summary|notes?)|as cited in|analyst (?:judge?ment|view)|[a-z]+ judge?ment|internal|assumption|working (?:file|paper)|\\bfacts?\\b file|own estimate")
META = re.compile(r"(?i)not in the facts|not in the (?:research|sources|data)|no (?:data|facts?|figures?) (?:found|available|provided)|"
                  r"unsourced|source missing|sources? (?:not|n/a)|\bTODO\b|to be (?:confirmed|determined|sourced)|"
                  r"verify against|the facts (?:do not|don't|provided)|figure (?:is )?missing|insert (?:figure|number)|placeholder")


def _lines_needed(sh):
    """(inches of height the text needs, inches the shape has) from the font size and width, or None when unknown.
    Chars per line ~ width_pt / (0.5 * size); line height 1.2 * size; paragraph spacing counted."""
    try:
        tf = sh.text_frame
        sizes = [r.font.size.pt for p in tf.paragraphs for r in p.runs if r.font.size]
        if not sizes or not tf.text.strip() or not sh.width or not sh.height:
            return None
        size = max(set(sizes), key=sizes.count)
        width_pt = max(10.0, sh.width / 12700 - 14)
        per = max(4, int(width_pt / (0.5 * size)))
        lines = 0
        for p in tf.paragraphs:
            tx = "".join(r.text for r in p.runs)
            lines += max(1, -(-len(tx) // per)) if tx.strip() else 0
        need = lines * size * 1.2 / 72 + 0.1
        return need, sh.height / 914400
    except Exception:                                      # noqa: BLE001
        return None


def lint(prs, min_words=45, max_title_words=30):
    """Problems a reviewer would raise, as plain strings: [(slide_no, text)]. Never raises."""
    bad = []
    W, H = prs.slide_width, prs.slide_height
    for i, sl in enumerate(prs.slides, 1):
        for sh in sl.shapes:                      # an empty box: a filled shape with no text that no text sits on
            if i > 1 and sh.shape_type == 1 and not (sh.has_text_frame and sh.text_frame.text.strip()) \
                    and sh.width * sh.height > 914400 * 914400 * 0.6 and sh.height > 914400 * 0.3 and sh.width > 914400 * 0.3:
                L, T, R, B = sh.left, sh.top, sh.left + sh.width, sh.top + sh.height
                if not any(o is not sh and o.has_text_frame and o.text_frame.text.strip() and o.left is not None
                           and o.left >= L - 20000 and o.top >= T - 20000 and o.left + o.width <= R + 20000 and o.top + o.height <= B + 20000
                           for o in sl.shapes):
                    bad.append((i, "an empty box: a filled shape with no text or exhibit on it"))
            if sh.has_text_frame:
                for para in sh.text_frame.paragraphs:
                    for r_ in para.runs:
                        if r_.font.name and r_.font.name != FONT:
                            bad.append((i, f"font {r_.font.name} differs from the deck font {FONT}")); break
        txts = []
        for sh in sl.shapes:
            if sh.left is not None and (sh.left < -10 or sh.top < -10 or sh.left + sh.width > W + 20000 or sh.top + sh.height > H + 20000):
                bad.append((i, f"a shape runs off the slide ({sh.shape_type})"))
            if sh.has_text_frame and not sh.has_table if hasattr(sh, "has_table") else sh.has_text_frame:
                need_ = _lines_needed(sh)
                if need_ and need_[0] > need_[1] * 1.2 + 0.05:
                    bad.append((i, f"text does not fit its shape ({need_[0]:.1f} in needed, {need_[1]:.1f} in available): '{sh.text_frame.text[:30]}...' - shorten it, enlarge the shape or shrink the font"))
            if sh.has_text_frame:
                t = sh.text_frame.text; txts.append(t)
                cap = (sh.width / 914400) * (sh.height / 914400) * 90     # ~words that fit at 12pt
                if len(t.split()) > cap and len(t.split()) > 15:
                    bad.append((i, f"text overflows its box: '{t[:40]}...'"))
            if sh.has_table:
                for r in sh.table.rows:
                    for c in r.cells: txts.append(c.text_frame.text)
        t = ' '.join(txts)
        if '\u2014' in t: bad.append((i, 'em dash in text'))
        for w_ in re.findall(r"\b[A-Z]{5,}\b", t):
            if w_ not in ('EBITDA', 'EBITA', 'WACC', 'LTM', 'NTM', 'IFRS', 'CAGR', 'NOPAT', 'GAAP'): bad.append((i, f'all-caps word {w_}'))
        if re.search(r"(?i)lorem|\bTBD\b|\bXX+\b|\[GAP", t) and i > 1: bad.append((i, 'placeholder or open gap left in the text'))
        m_ = META.search(t)
        if m_ and i > 1:
            bad.append((i, f"working-note text on a client page ('{m_.group(0)}'): find the figure or cut the claim, never print that it is missing"))
        first = [s for s in sl.shapes if s.has_text_frame and s.text_frame.text.strip()]
        ttl = first[0].text_frame.text if first else ''
        if i > 1:
            if len(ttl.split()) > max_title_words: bad.append((i, f'title is {len(ttl.split())} words'))
            if len(ttl.split()) < 8: bad.append((i, 'title is not a full-sentence action title'))
            if wordcount(sl) < min_words: bad.append((i, f'only {wordcount(sl)} words: a reading slide carries more'))
            if not re.search(r"(?i)source", t): bad.append((i, 'no source line'))
            for sh_ in sl.shapes:                              # a source line a client can check: publisher and year, not our working files
                if sh_.has_text_frame and re.match(r"(?i)\s*sources?\s*:", sh_.text_frame.text):
                    src_ = sh_.text_frame.text
                    if BAD_SOURCE.search(src_):
                        bad.append((i, f"the source line cites a working file or an unnamed basis ('{BAD_SOURCE.search(src_).group(0)}'): cite the publisher, document and year"))
                    elif not re.search(r"(19|20)\d\d|FY\s?\d\d", src_):
                        bad.append((i, "the source line has no year: give the edition or fiscal year of the figures, or the year it was accessed (accessed 2026) when the page carries no date"))
    titles = {}
    for i, sl in enumerate(prs.slides, 1):
        first = [x for x in sl.shapes if x.has_text_frame and x.text_frame.text.strip()]
        t = re.sub(r"\W+", " ", first[0].text_frame.text.lower()).strip() if first else ""
        if i > 1 and t:
            if t in titles: bad.append((i, f"same title as slide {titles[t]}: every page proves its own point"))
            titles.setdefault(t, i)
        for sh in sl.shapes:
            if not getattr(sh, "has_chart", False) or not sh.has_chart: continue
            ch = sh.chart
            try:
                plot = ch.plots[0]; vals = [v for s_ in plot.series for v in s_.values if v is not None]
                cats = list(plot.categories)
            except Exception: continue
            near = " ".join(x.text_frame.text for x in sl.shapes if x.has_text_frame and x is not sh).lower()
            if not ch.has_title and not re.search(r"\b(revenue|margin|yield|price|%|\$|cash|growth|multiple|ebitda|income|fcf|x\b)", near):
                bad.append((i, "a chart has no title or caption saying what it measures"))
            if vals and max(abs(v) for v in vals) > 0:
                top = max(abs(v) for v in vals)
                if any(0 < abs(v) < top * 0.04 for v in vals) and ch.chart_type in (51, 52, 57, 58, 59):
                    bad.append((i, "a bar is under 4% of the tallest, so it is nearly invisible: show that value as a labelled number instead"))
            if len(set(cats)) != len(cats): bad.append((i, "a chart repeats a category"))
            try:                                              # euros in the text, dollars on the axis (ferrari14/16)
                fmts = re.findall(r'formatCode="([^"]*)"', etree.tostring(ch._chartSpace).decode())
                page_ = " ".join(x.text_frame.text for x in sl.shapes if x.has_text_frame)
                if any("$" in f_ for f_ in fmts) and re.search(r"€|\bEUR\b|\bGBP\b|£|\bCHF\b", page_) and not re.search(r"\$|\bUSD\b", page_):
                    bad.append((i, "the chart's numbers are formatted in dollars but the page speaks in another currency: use that currency's format"))
                if any(re.fullmatch(r"\s*([\d.,]+)\s*[-–]\s*\1\s*", str(c_)) for c_ in cats):
                    bad.append((i, "a range label repeats one value (6 - 6): show the value, or give the real low and high"))
            except Exception as _e: SKIPPED.append(repr(_e)[:200])
    for i, sl in enumerate(prs.slides, 1):                     # dead whitespace: the body must be mostly filled
        if i == 1: continue
        grid = [[False] * 24 for _ in range(10)]                # body 0.5-12.8 in wide, 1.45-6.1 in high, 0.5 in cells
        for sh in sl.shapes:
            if sh.width is None or not (sh.has_chart or sh.has_table or (sh.has_text_frame and sh.text_frame.text.strip())): continue
            x0, x1 = sh.left / 914400, (sh.left + sh.width) / 914400
            y0, y1 = sh.top / 914400, (sh.top + sh.height) / 914400
            if sh.has_text_frame and not (sh.has_chart or sh.has_table):   # text fills only as far as it is written
                words = len(sh.text_frame.text.split()); y1 = min(y1, y0 + 0.25 + words / 9.0 * 0.28 * max(1, 1))
            for r in range(10):
                for c in range(24):
                    cx, cy = 0.5 + c * 0.52 + 0.26, 1.45 + r * 0.47 + 0.23
                    if x0 <= cx <= x1 and y0 <= cy <= y1: grid[r][c] = True
        fill = sum(map(sum, grid)) / 240.0
        if fill < 0.55: bad.append((i, f"the body is only {fill:.0%} filled: enlarge the exhibit or add evidence so no area sits empty"))
    # --- checks that answer what MDs flagged, in the system (never as prompt text)
    if len(prs.slides) >= 1:
        c1 = prs.slides[0]
        low = [sh for sh in c1.shapes if sh.has_text_frame and sh.text_frame.text.strip() and sh.top is not None and sh.top / 914400 > 4.3]
        if len(prs.slides) > 2 and not low:
            bad.append((1, "the cover's lower half is empty: pass sections=[...] to K.cover so it lists what the deck covers"))
    words_of = {}
    for i, sl in enumerate(prs.slides, 1):
        if i == 1:
            continue
        w_ = set(re.findall(r"[a-z]{5,}", " ".join(sh.text_frame.text.lower() for sh in sl.shapes if sh.has_text_frame)))
        words_of[i] = w_
    for i in words_of:
        for j in words_of:
            if j < i and min(len(words_of[i]), len(words_of[j])) >= 12:
                ov_ = len(words_of[i] & words_of[j]) / min(len(words_of[i]), len(words_of[j]))
                if ov_ >= 0.7:
                    bad.append((i, f"page {i} repeats the content of page {j} ({ov_:.0%} of its words): each page adds something new, so merge or cut one"))
    for i, sl in enumerate(prs.slides, 1):
        txt = " ".join(sh.text_frame.text for sh in sl.shapes if sh.has_text_frame)
        if i > 1 and re.search(r"(?i)\b(confirm (the )?edition|before release|to be confirmed|tbc|todo|draft note|placeholder|lorem)\b", txt):
            bad.append((i, "a draft note or placeholder is left on the page: resolve it or remove it"))
        boxes = [(sh, sh.left / 914400, sh.top / 914400, sh.width / 914400, sh.height / 914400) for sh in sl.shapes
                 if sh.has_text_frame and sh.text_frame.text.strip() and sh.width and not (sh.name or "").startswith("ov_")]
        for a_ in range(len(boxes)):
            for b_ in range(a_ + 1, len(boxes)):
                A_, B_ = boxes[a_], boxes[b_]
                ix = min(A_[1] + A_[3], B_[1] + B_[3]) - max(A_[1], B_[1])
                iy = min(A_[2] + A_[4], B_[2] + B_[4]) - max(A_[2], B_[2])
                if ix > 0.15 and iy > 0.15 and ix * iy > 0.25 * min(A_[3] * A_[4], B_[3] * B_[4]):
                    bad.append((i, f"text overlaps text: '{A_[0].text_frame.text[:25]}' and '{B_[0].text_frame.text[:25]}'"))
                    break
            else:
                continue
            break
        if i > 1:
            iv = sorted((sh.top / 914400, (sh.top + sh.height) / 914400) for sh in sl.shapes
                        if sh.width and sh.top is not None and 1.4 < sh.top / 914400 < 6.1 and
                        (sh.has_chart or sh.has_table or (sh.has_text_frame and sh.text_frame.text.strip())))
            reach, gap = 1.45, 0.0
            for y0, y1 in iv:
                gap = max(gap, y0 - reach); reach = max(reach, y1)
            gap = max(gap, 6.1 - reach)
            if iv and gap > 1.1:
                bad.append((i, f"a dead band of {gap:.1f} in sits between blocks on the page: close it by sizing the exhibits up"))
    return bad


def _dump_usage():
    out = _os.environ.get("DECK_OUT")
    if out:
        try:
            open(out + ".usage.json", "w").write(_json.dumps(USAGE))
        except Exception as _e:
            SKIPPED.append(repr(_e)[:200])   # the kit runs in the deck script, outside the app: kept, not logged


_atexit.register(_dump_usage)
