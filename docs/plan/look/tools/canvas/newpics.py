"""newpics.py AREA...: copies pictures not yet uploaded into asset/ and prints upload_asset file lists of at most 25; also names any other data: address."""
import sys,os,re,glob,json,shutil
b=json.load(open('blobs.json')); need=set(); odd=set()
for a in sys.argv[1:]:
    for f in glob.glob(f'/tmp/mp-look/boards/{a}/*.dc.html'):
        s=open(f).read(); need|=set(re.findall(r'asset/([A-Za-z0-9_.-]+)',s)); odd|=set(re.findall(r'data:[^)]{0,300}',s))
new=sorted(need-set(b)); H=os.getcwd()+'/asset/'
for n in new: shutil.copy('/tmp/mp-look/files/pages/'+n,H)
for i in range(0,len(new),25): print(json.dumps([{'name':n,'path':H+n} for n in new[i:i+25]]))
print(len(new),'new;',len(odd),'kinds of data: address (1 = the tick, handled by build.py)')
