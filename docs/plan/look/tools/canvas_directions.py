import json,os,re,datetime
ids="""2639662df56d58f4d29831f5a179519f a0840ca338002e0ee291a0ab657d8285 90bb3cca622b95d95d77c3ca5fcf8074 3a458f00b7f6048257444d94ca8f99a5 b1630b7373c192681cc336ca48081dc2 d1b33c15c42675088b13dc542520dd62 54f864f8483ddd2cbed8404e5b53fe03 22197107f2d6eb8102cdaf42d8a8f412 8d221f218910438cfe98e51a0893c6ce 6b7752611488d9d33faa4b4421a10429 075ce8360324af02e71efa5a3748d91c bb3a773fa22e9d5e7dab953a3eb7470f e4b5992cf7cbe0b2ab543c2b7243cfb4 bd53ead416c9718dd96da3e3209c1fc5 765e62f674265a7d74ef8fd97cefac74 6978ea6d13e7d08abaf44e778fe3a0f2 582a7da42b50a83ef7aa0877a85f9917 3e5676a6731d99302044f12b9ec5640e 1ad8ce76ad6eb6c5a1dd0702ec72440a 8280794c055d33c8444ca58edbc1635f 6679005116f7d8ced839b5f0ecdec5af 0fc8d6c22a919f1b43aef6c024253d06 e7abbe3012da96da86a526a6fe9aec3e 3a060187211af5fc53fe35d21bdf9349 7a4ca397f461127dd07213120aefea71 df9a9102d97a7da4982cbb57ddfb7da7 7c7e5ed81870015b094e0f3fc95432b6 fb33cac9bf67bedbc1cfc2207f6967af 57302c02281eddaee215bd74e4d92c0a d0b548fbe7d9d58e0765e08ac60cc268 605933a5b33dc29099d3570cbaf549b0""".split()
names=sorted(os.listdir('asset')); assert len(ids)==len(names)==31
blob={n:'/_blob/'+i for n,i in zip(names,ids)}; json.dump(blob,open('blobs.json','w'),indent=1)
rows=[('B','WorkLog','The work log (chosen)'),('A','Desk','The desk'),('C','Bench','The workbench')]
mom=[('Home','home'),('Chat','a finished memo'),('Permission','before an email goes out'),('Artifacts','her files'),('ChatDark','the memo, dark')]
boards,order,notes={},[],{}
for r,(k,p,t) in enumerate(rows):
    y=r*(900+420)
    notes['t'+k]={'x':0,'y':y-240,'text':t,'kind':'title1','maxW':7520}
    for c,(m,d) in enumerate(mom):
        fn='Main.dc.html' if r==c==0 else f'{p}-{m}.dc.html'
        s=open(f'/tmp/mp-look/boards/dir-{k}/{m}.dc.html').read()
        s=re.sub(r'asset/([A-Za-z0-9_.-]+)',lambda x:blob[x[1]],s); s=re.sub('<title>.*?</title>',f'<title>{t.replace(" (chosen)","")}: {d}</title>',s)
        open('project/'+fn,'w').write(s); boards[fn]={'x':c*1520,'y':y,'w':1440,'h':900,'title':f'{t.replace(" (chosen)","")}: {d}'}; order.append(fn)
S=dict(x=-760,w=640)
notes['v']={**S,'y':0,'fill':'green','size':'l','text':'Chosen by six reviewers who did not know who drew what. The work log came first for five of them: 7.97 out of 10, against 7.27 for the desk and 6.70 for the workbench. Reasons: old work is found fastest, waiting, running and failed are said in words, and the email question is the hardest to get wrong.'}
notes['t1']={**S,'y':1320,'fill':'gray','size':'l','text':'Taken from the desk: the large readable page with Open in Word, Mark a change and Show in folder beside it, the "Made from" files, "Send to me first", and "Your file is unchanged" after a failure.'}
notes['t2']={**S,'y':2640,'fill':'gray','size':'l','text':'Taken from the workbench: click a passage and type the change there, versions of a file, and ticking several files to ask about them together. Missing in all three and being added: the cost of this chat, and the name of the model.'}
json.dump({'v':3,'createdOnFiles':{'v':1,'at':datetime.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')},'title':'meshpool look: three directions','launch':{'view':'canvas'},'pages':[],'boards':boards,'order':order,'notes':notes,'designSystems':[]},open('project/canvas.json','w'),ensure_ascii=False,indent=1)
