import re,sys
OUT='/tmp/mp-look/boards/v2/'
def ic(n,s=18):
    t=open(f'package/icons/{n}.svg').read(); b=re.search(r'<svg[^>]*>(.*)</svg>',t,re.S)[1]; b=re.sub(r'\s+',' ',b).strip()
    b=re.sub(r'<(path|circle|rect|line|polyline)([^>]*?)\s*/>',r'<\1\2></\1>',b)
    return f'<svg width="{s}" height="{s}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{b}</svg>'
CSS='''body{margin:0}
.w{--bg:#FFF;--side:#F6F6F7;--card:#FFF;--fill:#F0F0F2;--fill2:#E6E6E9;--ink:#1B1C1F;--ink2:#62656D;--line:#E7E7EA;--blue:#0B66D8;--blue2:#0957B9;--link:#0B5FC9;--soft:#E9F2FE;--red:#C4291C;--sh:0 0 0 1px rgba(20,22,28,.07),0 2px 6px rgba(20,22,28,.05),0 12px 32px rgba(20,22,28,.08);--page:0 0 0 1px rgba(20,22,28,.08),0 6px 20px rgba(20,22,28,.10);--stage:#F1F1F3}
.w.dark{--bg:#1C1D20;--side:#151618;--card:#27282C;--fill:#2E3035;--fill2:#3A3C42;--ink:#F3F3F5;--ink2:#A6A9B1;--line:#313338;--blue:#2673DE;--blue2:#3C84EA;--link:#7DB3F8;--soft:#22344D;--red:#FF8A7E;--sh:0 0 0 1px rgba(255,255,255,.08),0 12px 32px rgba(0,0,0,.4);--page:0 0 0 1px rgba(255,255,255,.06),0 8px 24px rgba(0,0,0,.45);--stage:#131416}
.w{width:1440px;height:900px;display:flex;overflow:hidden;box-sizing:border-box;background:var(--bg);color:var(--ink);font:400 15px/22px -apple-system,BlinkMacSystemFont,"Segoe UI Variable Text","Segoe UI",Inter,sans-serif;-webkit-font-smoothing:antialiased}
.w *{box-sizing:border-box}.w button,.w input{font:inherit;color:inherit;margin:0;border:0;background:none}.w a{color:inherit;text-decoration:none}
.w h1,.w h2,.w h3,.w p{margin:0}.w svg{flex:none;display:block}
.b{height:32px;padding:0 12px!important;border-radius:8px;display:inline-flex;align-items:center;justify-content:center;gap:6px;font-weight:500!important;font-size:14px!important;line-height:20px!important;white-space:nowrap;flex:none}
.b.s{height:28px;padding:0 10px!important;font-size:13px!important}.b.l{height:40px;padding:0 18px!important;font-size:15px!important}
.b.p{background:var(--blue)!important;color:#FFF!important}.b.p.hv{background:var(--blue2)!important}
.b.q{background:var(--fill)!important}.b.q.hv{background:var(--fill2)!important}
.b.t.hv{background:var(--fill)!important}.b.i{width:32px;padding:0!important;color:var(--ink2)!important}
.b.fo{box-shadow:0 0 0 2px var(--bg),0 0 0 4px var(--blue)}.b.t.pr{background:var(--fill2)!important}.b.pr{transform:scale(.97);filter:brightness(.92)}.b.of{opacity:.4}
.side{width:260px;flex:none;background:var(--side);padding:16px 12px 12px;display:flex;flex-direction:column}
.logo{height:24px;margin:2px 8px 18px;align-self:flex-start;display:block}
.nav{height:34px;border-radius:8px;padding:0 10px;display:flex;align-items:center;gap:10px;font-size:14px}.nav svg{color:var(--ink2)}
.sec{font-size:13px;color:var(--ink2);padding:20px 10px 6px}
.ch{height:32px;border-radius:8px;padding:0 10px;display:flex;align-items:center;font-size:14px;gap:8px}.ch span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1}.ch.on{background:var(--fill2)}
.dot{width:8px;height:8px;border-radius:4px;background:var(--blue);flex:none}
.box{background:var(--card);border-radius:16px;box-shadow:var(--sh);padding:16px 12px 12px}.box .ph{color:var(--ink2);padding:0 6px;font-size:16px;line-height:24px}
.row{display:flex;align-items:center;gap:4px}.sp{flex:1}
.top{height:56px;flex:none;display:flex;align-items:center;gap:8px;padding:0 16px 0 24px}
.top h1{font-size:15px;font-weight:600}
.me{align-self:flex-end;background:var(--fill);border-radius:16px;padding:10px 16px;max-width:86%}
.small{font-size:13px;line-height:18px;color:var(--ink2)}
.file{display:flex;align-items:center;gap:14px;border-radius:12px;background:var(--fill);padding:10px 14px 10px 10px}
.file img{width:88px;border-radius:4px;box-shadow:var(--page);display:block}
.an{display:flex;align-items:center;gap:12px;min-height:52px;padding:8px 14px;border-radius:10px;width:100%;text-align:start}.an b{font-weight:500;display:block}.an.on{background:var(--soft)}
.an+.an{margin-top:2px}.key{min-width:22px;height:22px;border-radius:6px;background:var(--fill);color:var(--ink2);font-size:12px;line-height:22px;text-align:center;padding:0 6px;flex:none}.an.on .key{background:var(--blue);color:#FFF}
.qc{background:var(--card);border-radius:16px;box-shadow:var(--sh);padding:20px 12px 12px}.qc h2{font-size:18px;line-height:24px;font-weight:600;padding:0 14px 4px}'''
def page(name,title,body,h=900):
    for dark in (0,1):
        s=f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{title}{", dark" if dark else ""}</title>
<script src="./support.js"></script>
</head>
<body>
<x-dc>
<helmet>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&amp;display=swap">
<style>
{CSS}
</style>
</helmet>
<div class="w{" dark" if dark else ""}"{f' style="height:{h}px"' if h!=900 else ''}>
{body.replace("LOGO","logo-dark.png" if dark else "logo-light.png")}
</div>
</x-dc>
<script type="text/x-dc" data-dc-script data-props='{{"$preview":{{"width":1440,"height":{h}}}}}'>
class Component extends DCLogic {{
renderVals() {{
return {{}};
}}
}}
</script>
</body>
</html>
'''
        open(OUT+name+('Dark' if dark else '')+'.dc.html','w').write(s)
CH=['Crestline board deck','Office move memo','Savings tracker, new totals','Supplier letter, second draft','Westgate proposal','Questions from the chair','Lease terms side by side','Team CVs for the bid','ملخص خطة النمو','Interview notes, summary','Monday client news']
def side(on=None,n=11):
    r=''.join(f'<a class="ch{" on" if c==on else ""}" href="#"><span>{c}</span>{"<i class=dot></i>".replace("class=dot",chr(99)+"lass="+chr(34)+"dot"+chr(34)) if c=="Westgate proposal" else ""}</a>' for c in CH[:n])
    return f'''<nav class="side" aria-label="Main"><img class="logo" src="asset/LOGO" alt="meshpool">
<a class="nav" href="#">{ic("square-pen")}New chat</a><a class="nav" href="#">{ic("search")}Search</a><a class="nav" href="#">{ic("folder")}Projects</a><a class="nav" href="#">{ic("file")}Files</a><a class="nav" href="#">{ic("clock")}Scheduled</a><a class="nav" href="#">{ic("code-xml")}Code</a>
<div class="sec">Recent</div>{r}<div class="sp"></div>
<div class="row" style="padding:0 0 0 10px"><div class="sp"><div style="font-size:14px;font-weight:500;line-height:18px">Sara Haddad</div><div class="small">$0.29 today</div></div><button class="b i" aria-label="Settings">{ic("settings")}</button></div></nav>'''
def box(ph,wide=False,ready=False):
    return f'''<div class="box"><div class="ph" style="min-height:{56 if wide else 32}px">{ph}</div><div class="row"><button class="b i" aria-label="Add a file">{ic("plus",20)}</button><button class="b t" style="color:var(--ink2)!important">Asks first {ic("chevron-down",14)}</button><div class="sp"></div><button class="b t" style="color:var(--ink2)!important">DeepSeek V4.1 Flash {ic("chevron-down",14)}</button><button class="b i {'p' if ready else 'q'}" aria-label="Send">{ic("arrow-up",18)}</button></div></div>'''
eg=[('eg-market','Market entry','Where to go first, and why'),('eg-strategy','Board strategy','Four options, one recommendation'),('eg-pricing','Pricing review','Where the margin leaks away')]
cards=''.join(f'<a href="#" style="flex:1;min-width:0"><img src="asset/{a}.png" alt="Slide from the {b.lower()} deck" style="width:100%;display:block;border-radius:8px;box-shadow:var(--page)"><div style="font-weight:500;padding-top:12px">{b}</div><div class="small">{c}</div></a>' for a,b,c in eg)
page('Home','Home',side()+f'''<main style="flex:1;display:flex;flex-direction:column;align-items:center;padding-top:148px"><div style="width:760px">
<h1 style="font-size:32px;line-height:40px;font-weight:600;letter-spacing:-.4px;text-align:center;padding-bottom:28px">Good morning, Sara</h1>
{box("What would you like to make?",True)}
<div style="display:flex;align-items:baseline;padding:52px 2px 16px"><h2 style="font-size:15px;font-weight:600;flex:1">Start from a deck</h2><a class="small" style="color:var(--link)" href="#">See all</a></div>
<div style="display:flex;gap:20px">{cards}</div></div></main>''')
th=''.join(f'<button aria-label="Slide {i}" style="padding:0;border-radius:5px;{"box-shadow:0 0 0 2px var(--stage),0 0 0 4px var(--blue)" if i==5 else ""}"><img src="asset/bank-{i}.png" alt="" style="width:80px;display:block;border-radius:4px;box-shadow:var(--page)"></button>' for i in range(1,8))
page('Chat','A chat with the deck open',side('Crestline board deck')+f'''<main style="width:500px;flex:none;display:flex;flex-direction:column"><header class="top"><h1 class="sp">Crestline board deck</h1><button class="b i" aria-label="More">{ic("ellipsis")}</button></header>
<div style="flex:1;min-height:0;padding:12px 24px;display:flex;flex-direction:column;gap:20px"><div class="me">Make the board deck for the 2026 to 2028 strategy, from the strategy model</div>
<div style="display:flex;flex-direction:column;gap:12px"><p>The deck is ready. It asks the board to endorse the plan that lifts return on equity from 9.1% to 12.7% by 2028.</p><p>The $140 million envelope comes from the model. Please check the name on slide 1.</p>
<a class="file" href="#" style="margin-top:4px"><img src="asset/bank-1.png" alt=""><span class="sp"><span style="font-weight:500;display:block">Crestline strategy 2026-28</span><span class="small">PowerPoint, 10 slides</span></span></a>
<div class="row" style="margin-left:-7px"><button class="b i" aria-label="Copy">{ic("copy",16)}</button><button class="b i" aria-label="Try again">{ic("rotate-cw",16)}</button><span class="small" style="padding-left:6px">2 min, $0.21</span></div></div>
<div class="me">Make slide 5 easier to read from the back of the room</div>
<p>Done. The labels are larger and the small notes moved to the speaker notes.</p></div>
<div style="padding:0 20px 20px">{box("Ask for a change")}</div></main>
<section aria-label="Preview" style="flex:1;min-width:0;background:var(--stage);display:flex;flex-direction:column"><header class="top" style="padding:0 12px 0 20px"><div class="sp" style="min-width:0"><div style="font-weight:600;line-height:20px">Crestline strategy 2026-28</div></div><button class="b t" style="color:var(--link)!important">Ask for a change</button><button class="b p">Open in PowerPoint</button><button class="b i" aria-label="Close the preview">{ic("x")}</button></header>
<div style="flex:1;display:flex;align-items:center;justify-content:center;padding:0 24px"><img src="asset/bank-5.png" alt="Slide 5: four levers raise return on equity by 3.6 points to 12.7% by 2028" style="width:632px;border-radius:6px;box-shadow:var(--page);display:block"></div>
<div style="display:flex;gap:10px;padding:0 24px 12px;justify-content:center">{th}</div><div class="small" style="text-align:center;padding-bottom:18px">Slide 5 of 10</div></section>''')
def an(k,b,t='',on=0): return f'<button class="an{" on" if on else ""}"><span class="sp"><b>{b}</b>{f"""<span class="small">{t}</span>""" if t else ""}</span><span class="key">{k}</span></button>'
q=f'''<section class="qc" aria-label="Question"><h2>Who is this deck for?</h2><p class="small" style="padding:0 14px 12px">It decides how long it is and what comes first.</p>{an(1,"The board","One decision, about 10 slides",1)}{an(2,"The leadership team","Options and next steps, about 15 slides")}{an(3,"Investors","The story and the numbers, about 12 slides")}{an(4,"Something else","Say it in your own words")}
<div class="row" style="padding:12px 2px 0 14px;gap:8px"><span class="small sp">Arrow keys to move, Return to choose</span><button class="b t">Skip</button><button class="b p">Continue</button></div></section>'''
page('Question','A question',side('Crestline board deck')+f'''<main style="flex:1;display:flex;flex-direction:column"><header class="top"><h1 class="sp">Crestline board deck</h1><button class="b i" aria-label="More">{ic("ellipsis")}</button></header>
<div style="flex:1;display:flex;flex-direction:column;width:720px;align-self:center;padding:12px 0 24px;gap:20px"><div class="me">Make a deck about our strategy from the strategy model</div><p>I have read the strategy model. One thing changes the whole deck, so I would rather ask than guess.</p><div class="sp"></div>{q}</div></main>''')
def st(l,c): return f'<div style="display:flex;flex-direction:column;gap:8px;align-items:flex-start"><span class="small">{l}</span>{c}</div>'
rows=''
for lab,cl,tx in [('Main','p','Open in PowerPoint'),('Quiet','q','Show in folder'),('Plain','t','Ask for a change')]:
    c='style="color:var(--link)!important"' if cl=='t' else ''
    rows+=f'<div style="width:64px;font-weight:500">{lab}</div>'+''.join(f'<div><button class="b {cl} {s}" {c}>{tx}</button></div>' for s in ['','hv','pr','fo','of'])
hd='<div></div>'+''.join(f'<div class="small">{x}</div>' for x in ['Normal','Pointer over','Pressed','Keyboard','Off'])
icons=''.join(f'<div style="display:flex;flex-direction:column;align-items:center;gap:8px;width:74px"><span style="color:var(--ink)">{ic(n,20)}</span><span class="small">{l}</span></div>' for n,l in [('square-pen','New chat'),('search','Search'),('folder','Projects'),('file','Files'),('clock','Scheduled'),('code-xml','Code'),('settings','Settings'),('plus','Add'),('arrow-up','Send'),('square','Stop'),('copy','Copy'),('rotate-cw','Try again'),('mic','Speak'),('ellipsis','More'),('x','Close'),('chevron-down','Open list')])
ap=f'''<section class="qc" style="padding-top:18px"><h2>Send this email to 40 people?</h2><div style="display:grid;grid-template-columns:72px 1fr;gap:4px 8px;padding:8px 14px 14px;font-size:14px"><span style="color:var(--ink2)">To</span><span>Everyone at Harlow &amp; Reed</span><span style="color:var(--ink2)">Subject</span><span>We are moving to Aldgate</span><span style="color:var(--ink2)">Attached</span><span>Office move memo.docx</span></div>{an("1","Send it","It cannot be called back")}{an("2","Send it to me first")}{an("Esc","Don’t send","",1)}</section>'''
def hit(t,s,img=''): return f'<a class="an" href="#" style="min-height:44px;padding:6px 14px"><span class="sp"><b>{t}</b></span><span class="small">{s}</span></a>'
se=f'''<section class="qc" style="padding:6px 8px 10px"><div class="row" style="height:48px;padding:0 12px;gap:10px;font-size:16px;border-bottom:1px solid var(--line);margin-bottom:6px"><span style="color:var(--ink2)">{ic("search",18)}</span><span>crestline</span><span style="width:1.5px;height:20px;background:var(--blue);margin-left:-9px"></span></div>
<div class="small" style="padding:8px 14px 2px">Chats</div>{hit("Crestline board deck","Today").replace('class="an"','class="an on"')}{hit("Return on equity by lever","Monday")}<div class="small" style="padding:10px 14px 2px">Files</div>{hit("Crestline strategy 2026-28.pptx","Today")}{hit("Strategy model.xlsx","18 December")}<div class="small" style="padding:10px 14px 2px">Code</div>{hit("crestline-dashboard","12 December")}</section>'''
H='<h2 style="font-size:20px;line-height:28px;font-weight:600;padding-bottom:16px">'
page('Sheet','Buttons, icons, cards and search',f'''<div style="padding:48px 64px;width:1440px;display:grid;grid-template-columns:1fr 1fr;gap:48px 64px;align-content:start"><section style="grid-column:1/3">{H}Buttons</h2><div style="display:grid;grid-template-columns:88px repeat(5,176px);gap:18px 24px;align-items:center">{hd}{rows}</div>
<div style="display:flex;gap:40px;padding-top:30px;align-items:flex-start">{st("Large, 40",'<button class="b p l">Continue</button>')}{st("Regular, 32",'<button class="b p">Continue</button>')}{st("Small, 28",'<button class="b p s">Continue</button>')}{st("Icon, 32",f'<div class="row"><button class="b i" aria-label="Copy">{ic("copy",16)}</button><button class="b i q hv" aria-label="Try again">{ic("rotate-cw",16)}</button></div>')}{st("Side by side",'<div class="row" style="gap:8px"><button class="b q">Cancel</button><button class="b p">Save</button></div>')}</div></section>
<section style="grid-column:1/3">{H}Icons</h2><div style="display:flex;flex-wrap:nowrap;justify-content:space-between;margin:0 -12px">{icons}</div></section>
<section>{H}Asking before a risky step</h2>{ap}</section><section>{H}Search</h2>{se}</section></div>''',1000)
