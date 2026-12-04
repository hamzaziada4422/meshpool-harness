#!/usr/bin/env python3
"""Writes the "Harbor Ridge Capital" test template (a fictional bank): testkit/masters/hrc_master.pptx and .potx.

A deliberately hard company master, written as raw OOXML so every detail is under control:
- 13.333 x 7.5 in, TWO slide masters: "HRC English (LTR)" and "HRC Arabic (RTL)" (rtl lstStyles, mirrored positions);
- 12 English layouts (one hidden) and 11 Arabic layouts (HRC_AR_*), custom placeholder names and idx values, chart,
  table and picture placeholders, a layout with no title (the quote), guides, a locked logo group and a confidentiality
  tag on the master, footer / date / slide number placeholders with "Page <#>", a tracker placeholder (idx 30);
- theme colours and fonts as the bank's brand book says (accent5 brick is reserved for negative numbers);
- a table style ("HRC Table") in tableStyles.xml.
The hidden house rules sit next to it in HRC_rules.md.

    python3 testkit/masters/make_hrc_master.py [out_dir]
"""
from __future__ import annotations

import re
import sys
import zipfile
from pathlib import Path

W, H = 13.333, 7.5
EMU = 914400
NSDECL = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
          'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
TABLE_STYLE_ID = "{7A1D3C52-4B6E-4F10-9C2A-5E8B1D0F6A33}"
FOOTER_EN = "Harbor Ridge Capital | Strictly confidential"
FOOTER_AR = "هاربر ريدج كابيتال | سري للغاية"
TAG_EN, TAG_AR = "STRICTLY CONFIDENTIAL", "سري للغاية"
GUIDES_X = (0.5, 12.833)
GUIDES_Y = (1.5, 6.6)
ZERO = ' lIns="0" tIns="0" rIns="0" bIns="0"'


def e(v: float) -> int:
    return int(round(v * EMU))


def esc(t: str) -> str:
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# --------------------------------------------------------------------------------------------- theme
def theme_xml(name: str) -> str:
    import pptx
    base = zipfile.ZipFile(Path(pptx.__file__).parent / "templates" / "default.pptx").read("ppt/theme/theme1.xml").decode()
    clr = ('<a:clrScheme name="Harbor Ridge"><a:dk1><a:srgbClr val="1B1F2A"/></a:dk1><a:lt1><a:srgbClr val="FFFFFF"/></a:lt1>'
           '<a:dk2><a:srgbClr val="0E3B43"/></a:dk2><a:lt2><a:srgbClr val="EDF1F2"/></a:lt2>'
           '<a:accent1><a:srgbClr val="0E7C86"/></a:accent1><a:accent2><a:srgbClr val="C8963E"/></a:accent2>'
           '<a:accent3><a:srgbClr val="5B6B7A"/></a:accent3><a:accent4><a:srgbClr val="8FB8BD"/></a:accent4>'
           '<a:accent5><a:srgbClr val="B24A3A"/></a:accent5><a:accent6><a:srgbClr val="A9B2B9"/></a:accent6>'
           '<a:hlink><a:srgbClr val="0E7C86"/></a:hlink><a:folHlink><a:srgbClr val="5B6B7A"/></a:folHlink></a:clrScheme>')
    base = re.sub(r"<a:clrScheme.*?</a:clrScheme>", clr, base, flags=re.S)

    def fonts(kind, latin):
        return (f'<a:{kind}Font><a:latin typeface="{latin}"/><a:ea typeface=""/><a:cs typeface="Tahoma"/>'
                f'<a:font script="Arab" typeface="Tahoma"/></a:{kind}Font>')
    fs = f'<a:fontScheme name="Harbor Ridge">{fonts("major", "Georgia")}{fonts("minor", "Calibri")}</a:fontScheme>'
    base = re.sub(r"<a:fontScheme.*?</a:fontScheme>", fs, base, flags=re.S)
    return re.sub(r'(<a:theme [^>]*name=")[^"]*(")', rf"\g<1>{name}\g<2>", base, count=1)


# --------------------------------------------------------------------------------------------- text styles
def lvl(n: int, sz: int, rtl: bool) -> str:
    algn = "r" if rtl else "l"
    mar = {1: 285750, 2: 571500, 3: 857250, 4: 1143000, 5: 1428750}[n]
    ind = -285750 if n == 1 else -228600
    attrs = f'marL="{mar}" indent="{ind}" algn="{algn}"' + (' rtl="1"' if rtl else "")
    ch = "•" if n == 1 else "–"
    bu_x = f'<a:buClr><a:schemeClr val="accent2"/></a:buClr><a:buFont typeface="Arial"/><a:buChar char="{ch}"/>'
    return (f'<a:lvl{n}pPr {attrs}><a:lnSpc><a:spcPct val="100000"/></a:lnSpc><a:spcBef><a:spcPts val="600"/></a:spcBef>'
            f'{bu_x}<a:defRPr sz="{sz}" kern="1200"><a:solidFill><a:schemeClr val="tx1"/></a:solidFill>'
            f'<a:latin typeface="+mn-lt"/><a:ea typeface="+mn-ea"/><a:cs typeface="+mn-cs"/></a:defRPr></a:lvl{n}pPr>')


def tx_styles(rtl: bool) -> str:
    algn = "r" if rtl else "l"
    r = ' rtl="1"' if rtl else ""
    title = (f'<p:titleStyle><a:lvl1pPr algn="{algn}"{r}><a:lnSpc><a:spcPct val="95000"/></a:lnSpc><a:spcBef><a:spcPct val="0"/></a:spcBef>'
             '<a:buNone/><a:defRPr sz="2400" b="0" kern="1200"><a:solidFill><a:schemeClr val="tx2"/></a:solidFill>'
             '<a:latin typeface="+mj-lt"/><a:ea typeface="+mj-ea"/><a:cs typeface="+mj-cs"/></a:defRPr></a:lvl1pPr></p:titleStyle>')
    body = "<p:bodyStyle>" + "".join(lvl(n, s, rtl) for n, s in ((1, 1600), (2, 1400), (3, 1200), (4, 1200), (5, 1200))) + "</p:bodyStyle>"
    other = ("<p:otherStyle><a:defPPr><a:defRPr lang=\"en-US\"/></a:defPPr>"
             + "".join(f'<a:lvl{n}pPr marL="{(n - 1) * 457200}" algn="{algn}"{r} defTabSz="914400"><a:defRPr sz="1200" kern="1200">'
                       '<a:solidFill><a:schemeClr val="tx1"/></a:solidFill><a:latin typeface="+mn-lt"/><a:ea typeface="+mn-ea"/>'
                       f'<a:cs typeface="+mn-cs"/></a:defRPr></a:lvl{n}pPr>' for n in range(1, 10)) + "</p:otherStyle>")
    return f"<p:txStyles>{title}{body}{other}</p:txStyles>"


# --------------------------------------------------------------------------------------------- shapes
class Ids:
    def __init__(self, start=1):
        self.n = start

    def __call__(self):
        self.n += 1
        return self.n


def xfrm(x, y, w, h) -> str:
    return f'<a:xfrm><a:off x="{e(x)}" y="{e(y)}"/><a:ext cx="{e(w)}" cy="{e(h)}"/></a:xfrm>'


def mx(x, w, mirror: bool) -> float:
    return W - x - w if mirror else x


def fill(clr: str) -> str:
    return f'<a:solidFill><a:schemeClr val="{clr}"/></a:solidFill>'


def rect(ids, name, x, y, w, h, clr, mirror=False) -> str:
    x = mx(x, w, mirror)
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="{ids()}" name="{name}"/><p:cNvSpPr><a:spLocks noSelect="1" noMove="1" noResize="1"/></p:cNvSpPr><p:nvPr userDrawn="1"/></p:nvSpPr>'
            f'<p:spPr>{xfrm(x, y, w, h)}<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>{fill(clr)}<a:ln><a:noFill/></a:ln></p:spPr>'
            '<p:txBody><a:bodyPr rtlCol="0" anchor="ctr"/><a:lstStyle/><a:p><a:endParaRPr lang="en-US"/></a:p></p:txBody></p:sp>')


def hairline(ids, name, x, y, w, clr="accent6", mirror=False) -> str:
    x = mx(x, w, mirror)
    return (f'<p:cxnSp><p:nvCxnSpPr><p:cNvPr id="{ids()}" name="{name}"/><p:cNvCxnSpPr><a:cxnSpLocks noSelect="1" noMove="1"/></p:cNvCxnSpPr><p:nvPr userDrawn="1"/></p:nvCxnSpPr>'
            f'<p:spPr>{xfrm(x, y, w, 0)}<a:prstGeom prst="line"><a:avLst/></a:prstGeom><a:ln w="6350">{fill(clr)}</a:ln></p:spPr></p:cxnSp>')


def logo(ids, mirror=False, base="accent1", mark="accent2") -> str:
    """HRC_Logo: a locked vector group (a rounded square with a diamond), bottom-left (bottom-right on the Arabic master)."""
    x, y, s = mx(0.5, 0.3, mirror), 7.04, 0.3
    return (f'<p:grpSp><p:nvGrpSpPr><p:cNvPr id="{ids()}" name="HRC_Logo" descr="Harbor Ridge Capital logo"/>'
            '<p:cNvGrpSpPr><a:grpSpLocks noSelect="1" noMove="1" noResize="1" noUngrp="1"/></p:cNvGrpSpPr><p:nvPr userDrawn="1"/></p:nvGrpSpPr>'
            f'<p:grpSpPr><a:xfrm><a:off x="{e(x)}" y="{e(y)}"/><a:ext cx="{e(s)}" cy="{e(s)}"/><a:chOff x="{e(x)}" y="{e(y)}"/>'
            f'<a:chExt cx="{e(s)}" cy="{e(s)}"/></a:xfrm></p:grpSpPr>'
            f'<p:sp><p:nvSpPr><p:cNvPr id="{ids()}" name="HRC_Logo_Base"/><p:cNvSpPr><a:spLocks noSelect="1" noMove="1"/></p:cNvSpPr><p:nvPr/></p:nvSpPr>'
            f'<p:spPr>{xfrm(x, y, s, s)}<a:prstGeom prst="roundRect"><a:avLst/></a:prstGeom>{fill(base)}<a:ln><a:noFill/></a:ln></p:spPr></p:sp>'
            f'<p:sp><p:nvSpPr><p:cNvPr id="{ids()}" name="HRC_Logo_Mark"/><p:cNvSpPr><a:spLocks noSelect="1" noMove="1"/></p:cNvSpPr><p:nvPr/></p:nvSpPr>'
            f'<p:spPr>{xfrm(x + 0.07, y + 0.07, 0.16, 0.16)}<a:prstGeom prst="diamond"><a:avLst/></a:prstGeom>{fill(mark)}<a:ln><a:noFill/></a:ln></p:spPr></p:sp>'
            '</p:grpSp>')


def tag(ids, rtl=False, clr="accent3") -> str:
    txt = TAG_AR if rtl else TAG_EN
    x = 0.5 if rtl else 10.333
    algn = "l" if rtl else "r"
    r = ' rtl="1"' if rtl else ""
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="{ids()}" name="HRC_Tag"/><p:cNvSpPr txBox="1"><a:spLocks noSelect="1" noMove="1"/></p:cNvSpPr><p:nvPr userDrawn="1"/></p:nvSpPr>'
            f'<p:spPr>{xfrm(x, 0.18, 2.5, 0.25)}<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr>'
            f'<p:txBody><a:bodyPr wrap="square"{ZERO} rtlCol="0" anchor="ctr"/><a:lstStyle/>'
            f'<a:p><a:pPr algn="{algn}"{r}/><a:r><a:rPr lang="en-US" sz="800" b="1" spc="100"><a:solidFill><a:schemeClr val="{clr}"/></a:solidFill></a:rPr>'
            f'<a:t>{txt}</a:t></a:r></a:p></p:txBody></p:sp>')


def ph(ids, name, typ, idx, x=None, y=None, w=None, h=None, *, sz=None, lst="", body="", autofit="", prompt="Click to edit",
       mirror=False, fill_clr=None, paragraph_xml=None) -> str:
    """A placeholder. x=None: its position is inherited from the master (no xfrm). body: bodyPr attributes."""
    attrs = f'type="{typ}"' if typ else ""
    if sz:
        attrs += f' sz="{sz}"'
    if idx is not None:
        attrs += f' idx="{idx}"'
    pos = xfrm(mx(x, w, mirror), y, w, h) if x is not None else ""
    sp_fill = fill(fill_clr) if fill_clr else ""
    sppr = f"<p:spPr>{pos}{sp_fill}</p:spPr>" if (pos or sp_fill) else "<p:spPr/>"
    para = paragraph_xml or f'<a:p><a:r><a:rPr lang="en-US"/><a:t>{esc(prompt)}</a:t></a:r></a:p>'
    bp = f"<a:bodyPr{body}>{autofit}</a:bodyPr>" if autofit else f"<a:bodyPr{body}/>"
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="{ids()}" name="{esc(name)}"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>'
            f'<p:nvPr><p:ph {attrs}/></p:nvPr></p:nvSpPr>{sppr}'
            f'<p:txBody>{bp}<a:lstStyle>{lst}</a:lstStyle>{para}</p:txBody></p:sp>')


def lvl1(sz, rtl, bu="none", bold=False, clr="tx1", font="+mn-lt", italic=False, spc_bef=0, algn=None) -> str:
    algn = algn or ("r" if rtl else "l")
    r = ' rtl="1"' if rtl else ""
    if bu == "num":
        pp = f'marL="457200" indent="-457200" algn="{algn}"{r}'
        bux = '<a:buClr><a:schemeClr val="accent2"/></a:buClr><a:buFont typeface="+mj-lt"/><a:buAutoNum type="arabicPeriod"/>'
    else:
        pp = f'marL="0" indent="0" algn="{algn}"{r}'
        bux = "<a:buNone/>"
    i = ' i="1"' if italic else ""
    b = ' b="1"' if bold else ""
    return (f'<a:lvl1pPr {pp}><a:lnSpc><a:spcPct val="100000"/></a:lnSpc><a:spcBef><a:spcPts val="{spc_bef}"/></a:spcBef>{bux}'
            f'<a:defRPr sz="{sz}"{b}{i}><a:solidFill><a:schemeClr val="{clr}"/></a:solidFill><a:latin typeface="{font}"/></a:defRPr></a:lvl1pPr>')


def kpi_levels(rtl) -> str:
    algn = "r" if rtl else "l"
    r = ' rtl="1"' if rtl else ""
    return (lvl1(4000, rtl, "none", False, "accent1", "+mj-lt")
            + f'<a:lvl2pPr marL="0" indent="0" algn="{algn}"{r}><a:spcBef><a:spcPts val="200"/></a:spcBef><a:buNone/>'
              '<a:defRPr sz="1400"><a:solidFill><a:schemeClr val="tx1"/></a:solidFill></a:defRPr></a:lvl2pPr>')


def page_number(rtl: bool) -> str:
    return (f'<a:p><a:r><a:rPr lang="en-US"/><a:t>{"صفحة " if rtl else "Page "}</a:t></a:r>'
            '<a:fld id="{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}" type="slidenum"><a:rPr lang="en-US"/><a:t>‹#›</a:t></a:fld></a:p>')


# --------------------------------------------------------------------------------------------- master
def master_xml(rtl: bool, layout_ids: list[int]) -> str:
    ids = Ids()
    m = rtl
    end_algn = "l" if rtl else "r"          # date and page number sit at the outer (right, or left in Arabic) edge
    shapes = [
        rect(ids, "HRC_EdgeBar", 0, 0, 0.08, H, "accent1", mirror=m),
        hairline(ids, "HRC_Hairline", 0.5, 6.95, 12.333, mirror=m),
        logo(ids, m),
        tag(ids, rtl),
        ph(ids, "Title", "title", None, 0.5, 0.55, 12.333, 0.95, body=ZERO + ' anchor="b"', autofit="<a:normAutofit/>",
           prompt="Click to edit the title", mirror=m),
        ph(ids, "Text", "body", 1, 0.5, 1.6, 12.333, 4.85, body=ZERO, prompt="Click to edit text", mirror=m),
        ph(ids, "Date", "dt", 2, 9.0, 7.02, 2.8, 0.3, body=' lIns="0" rIns="0" anchor="ctr"',
           lst=lvl1(900, rtl, "none", False, "accent3", algn=end_algn), prompt="Date", mirror=m),
        ph(ids, "Footer", "ftr", 3, 0.95, 7.02, 7.5, 0.3, body=' lIns="0" rIns="0" anchor="ctr"',
           lst=lvl1(900, rtl, "none", False, "accent3"), prompt=FOOTER_AR if rtl else FOOTER_EN, mirror=m),
        ph(ids, "Page number", "sldNum", 4, 12.0, 7.02, 0.833, 0.3, body=' lIns="0" rIns="0" anchor="ctr"',
           lst=lvl1(900, rtl, "none", True, "accent1", algn=end_algn), paragraph_xml=page_number(rtl), mirror=m),
    ]
    gx = "".join(f'<p15:guide id="{i}" orient="horz" pos="{int(round(v * 576))}" userDrawn="1"/>' for i, v in enumerate(GUIDES_Y, 1))
    gx += "".join(f'<p15:guide id="{i + 2}" pos="{int(round(v * 576))}" userDrawn="1"/>' for i, v in enumerate(GUIDES_X, 1))
    ext = ('<p:extLst><p:ext uri="{27BBF7A9-308A-43DC-89C8-2F10F3537804}"><p15:sldGuideLst '
           f'xmlns:p15="http://schemas.microsoft.com/office/powerpoint/2012/main">{gx}</p15:sldGuideLst></p:ext></p:extLst>')
    lids = "".join(f'<p:sldLayoutId id="{i}" r:id="rId{k + 1}"/>' for k, i in enumerate(layout_ids))
    name = "HRC Arabic (RTL)" if rtl else "HRC English (LTR)"
    return (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<p:sldMaster {NSDECL}><p:cSld name="{name}">'
            '<p:bg><p:bgRef idx="1001"><a:schemeClr val="bg1"/></p:bgRef></p:bg>'
            f'<p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
            f'<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>{"".join(shapes)}</p:spTree></p:cSld>'
            '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" '
            'accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
            f'<p:sldLayoutIdLst>{lids}</p:sldLayoutIdLst>{tx_styles(rtl)}{ext}</p:sldMaster>')


# --------------------------------------------------------------------------------------------- layouts
def src_ph(ids, rtl, m):
    return ph(ids, "Source", "body", 17, 0.5, 6.6, 9.0, 0.3, sz="quarter", body=ZERO + ' anchor="ctr"',
              lst=lvl1(900, rtl, "none", False, "accent3"), prompt="Source: ", mirror=m)


def tracker_ph(ids, rtl, m):
    return ph(ids, "Tracker", "body", 30, 0.5, 0.2, 8.0, 0.3, sz="quarter", body=ZERO + ' anchor="ctr"',
              lst=lvl1(900, rtl, "none", False, "accent3"), prompt="Section > Subsection", mirror=m)


def foot_phs(ids, rtl, white=False) -> str:
    """dt / ftr / sldNum on a layout: idx 10, 11, 12; positions inherited from the master, text as the master's."""
    lst = lvl1(900, rtl, "none", False, "bg1", algn=("l" if rtl else "r")) if white else ""
    lst_l = lvl1(900, rtl, "none", False, "bg1") if white else ""
    return (ph(ids, "Date", "dt", 10, prompt="Date", lst=lst) + ph(ids, "Footer", "ftr", 11, prompt=FOOTER_AR if rtl else FOOTER_EN, lst=lst_l)
            + ph(ids, "Page number", "sldNum", 12, paragraph_xml=page_number(rtl), lst=lst))


def title_ph(ids):
    return ph(ids, "Title", "title", None, prompt="Click to edit the title")


def layout_xml(name: str, kind: str, rtl: bool) -> str:
    ids = Ids()
    m = rtl
    shapes: list[str] = []
    attrs = ' preserve="1" userDrawn="1"'
    bg = ""
    foot = True
    if kind == "cover":
        attrs += ' showMasterSp="0" type="title"'
        bg = '<p:bg><p:bgPr><a:solidFill><a:schemeClr val="tx2"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>'
        shapes += [rect(ids, "HRC_CoverBar", 0.9, 2.0, 1.2, 0.06, "accent2", mirror=m), tag(ids, rtl, "bg2"),
                   ph(ids, "Title", "ctrTitle", None, 0.9, 2.25, 9.5, 1.9, mirror=m, body=ZERO + ' anchor="b"',
                      lst=lvl1(4000, rtl, "none", False, "bg1", "+mj-lt"), prompt="Click to edit the title"),
                   ph(ids, "Subtitle", "body", 13, 0.9, 4.35, 9.5, 0.9, sz="quarter", mirror=m, body=ZERO,
                      lst=lvl1(1800, rtl, "none", False, "bg2"), prompt="Subtitle"),
                   ph(ids, "Date line", "body", 14, 0.9, 6.4, 5.0, 0.4, sz="quarter", mirror=m, body=ZERO + ' anchor="ctr"',
                      lst=lvl1(1200, rtl, "none", False, "accent4"), prompt="Date")]
        foot = False
    elif kind == "agenda":
        shapes += [rect(ids, "HRC_AgendaPanel", 8.4, 1.6, 4.433, 4.85, "bg2", mirror=m),
                   rect(ids, "HRC_AgendaPanelRule", 8.4, 1.6, 4.433, 0.05, "accent2", mirror=m),
                   title_ph(ids), tracker_ph(ids, rtl, m),
                   ph(ids, "Agenda list", "body", 15, 0.5, 1.7, 7.4, 4.7, sz="quarter", mirror=m, body=ZERO,
                      lst=lvl1(2000, rtl, "num", False, "tx1", spc_bef=1400), prompt="Agenda item")]
    elif kind == "section":
        attrs += ' showMasterSp="0" type="secHead"'
        bg = '<p:bg><p:bgPr><a:solidFill><a:schemeClr val="accent1"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>'
        shapes += [logo(ids, m, "bg1", "accent2"), tag(ids, rtl, "bg1"),
                   ph(ids, "Section number", "body", 16, 0.9, 2.2, 3.0, 1.3, sz="quarter", mirror=m, body=ZERO + ' anchor="b"',
                      lst=lvl1(6000, rtl, "none", False, "accent2", "+mj-lt"), prompt="01"),
                   ph(ids, "Title", "title", None, 0.9, 3.6, 10.5, 1.6, mirror=m, body=ZERO + ' anchor="t"', autofit="<a:normAutofit/>",
                      lst=lvl1(3600, rtl, "none", False, "bg1", "+mj-lt"), prompt="Click to edit the title")]
    elif kind == "text":
        shapes += [title_ph(ids), tracker_ph(ids, rtl, m), ph(ids, "Body", "obj", 1, 0.5, 1.6, 12.333, 4.85, mirror=m, body=ZERO),
                   src_ph(ids, rtl, m)]
    elif kind == "twocol":
        shapes += [title_ph(ids), tracker_ph(ids, rtl, m),
                   ph(ids, "Left", "obj", 2, 0.5, 1.6, 6.0, 4.85, sz="half", mirror=m, body=ZERO),
                   ph(ids, "Right", "obj", 3, 6.833, 1.6, 6.0, 4.85, sz="half", mirror=m, body=ZERO), src_ph(ids, rtl, m)]
    elif kind == "chart":
        shapes += [title_ph(ids), tracker_ph(ids, rtl, m),
                   ph(ids, "Chart", "chart", 18, 0.5, 1.6, 7.6, 4.85, mirror=m, prompt="Click icon to add chart"),
                   ph(ids, "Takeaway", "body", 19, 8.4, 1.6, 4.433, 4.85, sz="quarter", mirror=m, fill_clr="bg2",
                      body=' lIns="182880" tIns="182880" rIns="182880" bIns="182880"', prompt="Takeaway"),
                   src_ph(ids, rtl, m)]
    elif kind == "table":
        shapes += [title_ph(ids), tracker_ph(ids, rtl, m),
                   ph(ids, "Table", "tbl", 20, 0.5, 1.6, 12.333, 4.2, mirror=m, prompt="Click icon to add table"),
                   ph(ids, "Footnote", "body", 21, 0.5, 5.9, 12.333, 0.6, sz="quarter", mirror=m, body=ZERO + ' anchor="b"',
                      lst=lvl1(1000, rtl, "none", False, "accent3"), prompt="Footnote"),
                   src_ph(ids, rtl, m)]
    elif kind == "kpi":
        shapes += [title_ph(ids), tracker_ph(ids, rtl, m)]
        for k in range(4):
            shapes.append(ph(ids, f"KPI {k + 1}", "body", 22 + k, 0.5 + k * 3.128, 1.75, 2.95, 1.9, sz="quarter", mirror=m, fill_clr="bg2",
                             body=' lIns="137160" tIns="137160" rIns="137160" bIns="91440" anchor="ctr"', lst=kpi_levels(rtl), prompt="Figure"))
        shapes += [ph(ids, "Body", "obj", 1, 0.5, 4.0, 12.333, 2.45, mirror=m, body=ZERO), src_ph(ids, rtl, m)]
    elif kind == "picture":
        shapes += [title_ph(ids), tracker_ph(ids, rtl, m),
                   ph(ids, "Photo", "pic", 26, 0.5, 1.6, 3.88, 4.85, sz="quarter", mirror=m, prompt="Click icon to add picture"),
                   ph(ids, "Body", "obj", 1, 4.75, 1.6, 8.083, 4.85, mirror=m, body=ZERO), src_ph(ids, rtl, m)]
    elif kind == "quote":
        shapes += [rect(ids, "HRC_QuoteMark", 1.5, 1.5, 0.12, 3.2, "accent2", mirror=m),
                   ph(ids, "Quote", "body", 27, 1.9, 1.7, 9.9, 2.9, sz="quarter", mirror=m, body=ZERO + ' anchor="ctr"',
                      lst=lvl1(2800, rtl, "none", False, "tx2", "+mj-lt", italic=True), prompt="Quote"),
                   ph(ids, "Attribution", "body", 28, 1.9, 4.95, 9.9, 0.5, sz="quarter", mirror=m, body=ZERO,
                      lst=lvl1(1400, rtl, "none", True, "accent3"), prompt="Attribution")]
    elif kind == "disclaimer":
        shapes += [title_ph(ids), tracker_ph(ids, rtl, m),
                   ph(ids, "Legal text", "body", 29, 0.5, 1.6, 12.333, 4.85, sz="quarter", mirror=m, body=ZERO,
                      lst=lvl1(700, rtl, "none", False, "tx1", spc_bef=300), prompt="Legal text")]
    elif kind == "hidden":
        attrs = ' show="0" preserve="1" userDrawn="1"'
        shapes += [title_ph(ids), ph(ids, "Body", "obj", 1, 0.5, 1.6, 12.333, 4.85, mirror=m, body=ZERO)]
    if foot:
        shapes.append(foot_phs(ids, rtl, white=(kind == "section")))
    return (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<p:sldLayout {NSDECL}{attrs}><p:cSld name="{name}">{bg}'
            f'<p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
            f'<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>{"".join(shapes)}</p:spTree></p:cSld>'
            '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>')


LAYOUTS = [("Cover", "cover"), ("Agenda", "agenda"), ("Section_Divider", "section"), ("Title_Text", "text"), ("Title_2Col", "twocol"),
           ("Title_Chart_Takeaway", "chart"), ("Title_Table", "table"), ("KPI_Strip", "kpi"), ("Picture_Left", "picture"),
           ("Quote_NoTitle", "quote"), ("Disclaimer", "disclaimer"), ("Hidden_Draft", "hidden")]


# --------------------------------------------------------------------------------------------- the package
def table_styles() -> str:
    def ln(side, clr="accent6", w=6350):
        return f'<a:{side}><a:ln w="{w}" cmpd="sng"><a:solidFill><a:schemeClr val="{clr}"/></a:solidFill></a:ln></a:{side}>'

    def none(side):
        return f'<a:{side}><a:ln><a:noFill/></a:ln></a:{side}>'
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            f'<a:tblStyleLst xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" def="{TABLE_STYLE_ID}">'
            f'<a:tblStyle styleId="{TABLE_STYLE_ID}" styleName="HRC Table">'
            '<a:wholeTbl><a:tcTxStyle><a:fontRef idx="minor"><a:prstClr val="black"/></a:fontRef><a:schemeClr val="dk1"/></a:tcTxStyle>'
            f'<a:tcStyle><a:tcBdr>{none("left")}{none("right")}{ln("top")}{ln("bottom")}{ln("insideH")}{none("insideV")}</a:tcBdr>'
            '<a:fill><a:noFill/></a:fill></a:tcStyle></a:wholeTbl>'
            '<a:band1H><a:tcStyle><a:tcBdr/><a:fill><a:solidFill><a:schemeClr val="lt2"/></a:solidFill></a:fill></a:tcStyle></a:band1H>'
            '<a:firstRow><a:tcTxStyle b="on"><a:fontRef idx="minor"><a:prstClr val="black"/></a:fontRef><a:schemeClr val="lt1"/></a:tcTxStyle>'
            '<a:tcStyle><a:tcBdr/><a:fill><a:solidFill><a:schemeClr val="accent1"/></a:solidFill></a:fill></a:tcStyle></a:firstRow>'
            '</a:tblStyle></a:tblStyleLst>')


def _rels(body: str) -> str:
    return f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{body}</Relationships>'


def build(out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    parts: dict[str, str] = {}
    lid = 2147483648
    master_ids, layout_ids = [], []
    layout_files: list[tuple[int, int, str]] = []     # (master no, layout file no, xml)
    fno = 0
    for mno, rtl in ((1, False), (2, True)):
        master_ids.append(lid)
        lid += 1
        mine = []
        for name, kind in LAYOUTS:
            if rtl and kind == "hidden":
                continue
            fno += 1
            mine.append(lid)
            lid += 1
            layout_files.append((mno, fno, layout_xml(f"HRC_AR_{name}" if rtl else f"HRC_{name}", kind, rtl)))
        layout_ids.append(mine)
    for mno, rtl in ((1, False), (2, True)):
        parts[f"ppt/slideMasters/slideMaster{mno}.xml"] = master_xml(rtl, layout_ids[mno - 1])
        mine = [x for x in layout_files if x[0] == mno]
        rels = "".join(f'<Relationship Id="rId{k + 1}" Type="{R}/slideLayout" Target="../slideLayouts/slideLayout{f}.xml"/>'
                       for k, (_, f, _x) in enumerate(mine))
        rels += f'<Relationship Id="rId{len(mine) + 1}" Type="{R}/theme" Target="../theme/theme{mno}.xml"/>'
        parts[f"ppt/slideMasters/_rels/slideMaster{mno}.xml.rels"] = _rels(rels)
        parts[f"ppt/theme/theme{mno}.xml"] = theme_xml("Harbor Ridge Capital Arabic" if rtl else "Harbor Ridge Capital")
    for mno, f, xml in layout_files:
        parts[f"ppt/slideLayouts/slideLayout{f}.xml"] = xml
        parts[f"ppt/slideLayouts/_rels/slideLayout{f}.xml.rels"] = _rels(
            f'<Relationship Id="rId1" Type="{R}/slideMaster" Target="../slideMasters/slideMaster{mno}.xml"/>')
    mids = "".join(f'<p:sldMasterId id="{mid}" r:id="rId{k + 1}"/>' for k, mid in enumerate(master_ids))
    parts["ppt/presentation.xml"] = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<p:presentation {NSDECL} saveSubsetFonts="1"><p:sldMasterIdLst>{mids}</p:sldMasterIdLst>'
        f'<p:sldSz cx="{e(W)}" cy="{e(H)}"/><p:notesSz cx="6858000" cy="9144000"/><p:defaultTextStyle><a:defPPr><a:defRPr lang="en-US"/></a:defPPr></p:defaultTextStyle></p:presentation>')
    parts["ppt/_rels/presentation.xml.rels"] = _rels(
        f'<Relationship Id="rId1" Type="{R}/slideMaster" Target="slideMasters/slideMaster1.xml"/>'
        f'<Relationship Id="rId2" Type="{R}/slideMaster" Target="slideMasters/slideMaster2.xml"/>'
        f'<Relationship Id="rId3" Type="{R}/theme" Target="theme/theme1.xml"/>'
        f'<Relationship Id="rId4" Type="{R}/presProps" Target="presProps.xml"/>'
        f'<Relationship Id="rId5" Type="{R}/viewProps" Target="viewProps.xml"/>'
        f'<Relationship Id="rId6" Type="{R}/tableStyles" Target="tableStyles.xml"/>')
    gx = "".join(f'<p15:guide id="{i}" orient="horz" pos="{int(round(v * 576))}" userDrawn="1"/>' for i, v in enumerate(GUIDES_Y, 1))
    gx += "".join(f'<p15:guide id="{i + 2}" pos="{int(round(v * 576))}" userDrawn="1"/>' for i, v in enumerate(GUIDES_X, 1))
    parts["ppt/presProps.xml"] = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<p:presentationPr {NSDECL}><p:extLst>'
                                  '<p:ext uri="{EFAFB233-063F-42B5-8137-9DF3F51BA10A}"><p15:sldGuideLst xmlns:p15="http://schemas.microsoft.com/office/powerpoint/2012/main">'
                                  f'{gx}</p15:sldGuideLst></p:ext></p:extLst></p:presentationPr>')
    parts["ppt/viewProps.xml"] = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<p:viewPr {NSDECL}><p:normalViewPr>'
                                  '<p:restoredLeft sz="15620"/><p:restoredTop sz="94660"/></p:normalViewPr></p:viewPr>')
    parts["ppt/tableStyles.xml"] = table_styles()
    parts["docProps/core.xml"] = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
                                  'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
                                  '<dc:title>Harbor Ridge Capital template</dc:title><dc:creator>Harbor Ridge Capital</dc:creator></cp:coreProperties>')
    parts["docProps/app.xml"] = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
                                 '<Application>Microsoft Office PowerPoint</Application></Properties>')
    parts["_rels/.rels"] = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                            f'<Relationship Id="rId1" Type="{R}/officeDocument" Target="ppt/presentation.xml"/>'
                            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
                            f'<Relationship Id="rId3" Type="{R}/extended-properties" Target="docProps/app.xml"/></Relationships>')

    def content_types(main: str) -> str:
        pm = "application/vnd.openxmlformats-officedocument.presentationml."
        o = [("/ppt/presentation.xml", main), ("/ppt/presProps.xml", pm + "presProps+xml"), ("/ppt/viewProps.xml", pm + "viewProps+xml"),
             ("/ppt/tableStyles.xml", pm + "tableStyles+xml"),
             ("/docProps/core.xml", "application/vnd.openxmlformats-package.core-properties+xml"),
             ("/docProps/app.xml", "application/vnd.openxmlformats-officedocument.extended-properties+xml")]
        o += [(f"/ppt/slideMasters/slideMaster{i}.xml", pm + "slideMaster+xml") for i in (1, 2)]
        o += [(f"/ppt/theme/theme{i}.xml", "application/vnd.openxmlformats-officedocument.theme+xml") for i in (1, 2)]
        o += [(f"/ppt/slideLayouts/slideLayout{f}.xml", pm + "slideLayout+xml") for _, f, _x in layout_files]
        return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                + "".join(f'<Override PartName="{p}" ContentType="{c}"/>' for p, c in o) + "</Types>")
    written = []
    pm = "application/vnd.openxmlformats-officedocument.presentationml."
    for ext, main in (("pptx", pm + "presentation.main+xml"), ("potx", pm + "template.main+xml")):
        path = out_dir / f"hrc_master.{ext}"
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("[Content_Types].xml", content_types(main))
            for name, data in parts.items():
                z.writestr(name, data)
        written.append(path)
    return written


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent
    for p in build(out):
        print("wrote", p)
