import sys,os,itertools
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer
from fontTools import subset
R=lambda s:[c for p in s.split(',') for c in (lambda a:range(int(a[0],16),int(a[-1],16)+1))(p.strip().replace('U+','').split('-'))]
LAT='U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2190-2193,U+2212,U+2215,U+FEFF,U+FFFD'
EXT='U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C1,U+2113'
AR='U+0600-0669,U+066A-066D,U+0670-06D3,U+06D4-06ED,U+06F0-06F9,U+200C-200F,U+2066-2069,U+FDFC,U+FEFF,U+0020,U+00A0'
# Arabic language only (UI + documents in Arabic), not Persian/Urdu etc
AR1='U+060C,U+0615,U+061B-061C,U+061F,U+0621-063A,U+0640-0656,U+0660-066C,U+0670-0671,U+067E,U+0686,U+0698,U+06A4,U+06A9,U+06AF,U+06CC,U+06D4,U+06F0-06F9,U+200C-200F,U+0020,U+00A0,U+20C1'
def cut(src,out,cps,axes=None,feats=None,hint=False):
    f=TTFont(src)
    if axes:
        import io; b=io.BytesIO(); instancer.instantiateVariableFont(f,axes).save(b); b.seek(0); f=TTFont(b)
        if 'gvar' in f: [f['gvar'].variations.setdefault(g,[]) for g in f.getGlyphOrder()]
    o=subset.Options(); o.flavor='woff2'; o.hinting=hint; o.desubroutinize=True; o.name_IDs=[1,2,3,4,6,13,14]; o.notdef_outline=True
    o.layout_features=feats or ['kern','mark','mkmk','ccmp','locl','liga','calt','rlig','init','medi','fina','isol','tnum','rclt','curs','case']
    s=subset.Subsetter(o); s.populate(unicodes=R(cps)); s.subset(f); f.flavor='woff2'; f.save(out); n=len(f.getGlyphOrder()); print(out,os.path.getsize(out),n,'glyphs'); 
if __name__=='__main__':
    for lab,ax in {'w400-700_wd100':dict(wdth=100,wght=(400,700)),'w400-600_wd100':dict(wdth=100,wght=(400,600)),'w400-650_wd100-112':dict(wdth=(100,112),wght=(400,650)),'w400-700_wd100-125':dict(wdth=(100,125),wght=(400,700))}.items():
        cut('Archivo.ttf',f'a-{lab}-lat.woff2',LAT,ax); cut('Archivo.ttf',f'a-{lab}-ext.woff2',EXT,ax)
    for w in(400,600): cut('Archivo.ttf',f'a-static{w}-lat.woff2',LAT,dict(wdth=100,wght=w))
    for w in['Regular','Medium','SemiBold','Bold']: cut(f'PlexAr-{w}.ttf',f'ar-plex-{w}.woff2',AR1)
    cut('NotoAr.ttf','ar-noto.woff2',AR1,dict(wdth=100,wght=(400,600)))
    cut('NotoKufi.ttf','ar-kufi.woff2',AR1,dict(wght=(400,600)))
    cut('Vazir.ttf','ar-vazir.woff2',AR1,dict(wght=(400,600)))
    cut('ReadexPro.ttf','ar-readex.woff2',AR1,dict(HEXP=0,wght=(400,600)))
    cut('Alexandria.ttf','ar-alexandria.woff2',AR1,dict(wght=(400,600)))
    cut('Rubik.ttf','ar-rubik.woff2',AR1,dict(wght=(400,600)))
    cut('Tajawal-R.ttf','ar-tajawal-R.woff2',AR1); cut('Tajawal-B.ttf','ar-tajawal-B.woff2',AR1)
