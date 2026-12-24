"""Builds project/ from the boards. Add an area: add its page to PAGES. If canvas-live.json exists (the live project/canvas.json,
read again before each later publish) its positions, notes and keys are kept and only new boards and notes are added."""
import json,os,re,datetime
B='/tmp/mp-look/boards'; blob=json.load(open('blobs.json'))
TICK="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16' fill='none' stroke='%23fff' stroke-width='2'%3E%3Cpath d='M3 8.500 6.500 12 13 4.500'/%3E%3C/svg%3E"
# page id, page name, area folder, file prefix, rows of (row title, [(board, plain title)])
PAGES=[('core','Core screens','system','',[
 ('Every day',[('Home','Home'),('Chat','A finished memo'),('Permission','Before an email goes out'),('Artifacts','Your files'),('Search','Search files and chats')]),
 ('In a chat',[('ChatMark','Ask for a change on the page'),('ChatLong','A long chat'),('PermissionNotSent','After you choose not to send'),('PermissionSentToMe','After you send it to yourself first'),('ArtifactsList','Your files as a list'),('HomePastDay','Looking back at earlier days')]),
 ('Dark and Arabic',[('ChatDark','A finished memo, dark'),('HomeArabic','Home in Arabic'),('ChatArabic','A finished summary in Arabic'),('PermissionArabic','Before an email goes out, in Arabic'),('ArtifactsArabic','Your files in Arabic')]),
 ('Narrow and large text',[('Home760','Home in a narrow window'),('Chat200','A finished memo, text twice as large'),('Permission200','Before an email goes out, text twice as large'),('Artifacts200','Your files, text twice as large')]),
 ('Parts',[('Parts','Every button, field and card'),('PartsDark','Every button, field and card, dark')])])]
from areas import AREAS
PAGES+=[a[:5] for a in AREAS]
boards,order,notes={},[],{}
for pid,pname,area,pre,rows in PAGES:
    y=0
    for r,(rt,items) in enumerate(rows):
        x=h=0; row=[]
        for m,t in items:
            s=open(f'{B}/{area}/{m}.dc.html').read()
            w,hh=map(int,re.search(r'"\$preview":\{"width":(\d+),"height":(\d+)\}',s).groups())
            s=re.sub(r'asset/([A-Za-z0-9_.-]+)',lambda k:blob[k[1]],s).replace(TICK,blob['tick.svg'])
            assert 'data:image' not in s and 'asset/' not in s,m
            fn='Main.dc.html' if area=='system' and m=='Home' else f'{pre}{m}.dc.html'
            assert fn not in boards,fn
            open('project/'+fn,'w').write(s)
            boards[fn]={'x':x,'y':y,'w':w,'h':hh,'title':t,'page':pid}; order.append(fn)
            x+=w+80; h=max(h,hh)
        notes[f'{pid}-row{r+1}']={'x':0,'y':y-240,'text':rt,'kind':'title1','maxW':max(x-80,1440),'page':pid}
        y+=h+420
notes['core-passed']={'x':-760,'y':0,'w':640,'fill':'green','size':'l','page':'core','text':'Passed: six new reviewers scored these about 8.7 out of 10, none under 7, and finished every task. Say what you would change: comments here are read first.'}
for a in AREAS: notes[a[0]+'-passed']={'x':-760,'y':0,'w':640,'fill':'green','size':'l','page':a[0],'text':a[5]}
new={'v':3,'createdOnFiles':{'v':1,'at':datetime.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')},'title':'meshpool look: the screens','launch':{'view':'canvas','page':'core'},'pages':[{'id':p[0],'name':p[1]} for p in PAGES],'boards':boards,'order':order,'notes':notes,'designSystems':[]}
if os.path.exists('canvas-live.json'):
    old=json.load(open('canvas-live.json'))
    for k in ('boards','notes'): old[k]={**new[k],**old.get(k,{})}
    n=old['notes'].get('core-passed')
    if n and 'about 8.7 out of 10' in n['text']: n['text']=n['text'].replace('about 8.7 out of 10','8.76 out of 10')
    old['order']=old['order']+[f for f in order if f not in old['order']]
    have=[p['id'] for p in old['pages']]; old['pages']+= [p for p in new['pages'] if p['id'] not in have]
    new=old
json.dump(new,open('project/canvas.json','w'),ensure_ascii=False,indent=1)
print({p[0]:sum(b.get('page')==p[0] for b in new['boards'].values()) for p in PAGES}, sum(os.path.getsize('project/'+f) for f in os.listdir('project')))
