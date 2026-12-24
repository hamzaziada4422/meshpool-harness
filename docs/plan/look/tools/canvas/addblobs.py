"""addblobs.py FOLDER PAIRS: PAIRS = file with 'sha-prefix id' per line, from upload_asset answers. Matches by sha256 of the source file."""
import sys,hashlib,os,json
b=json.load(open('blobs.json')) if os.path.exists('blobs.json') else {}
sh={hashlib.sha256(open(os.path.join(d,f),'rb').read()).hexdigest():f for d in ('asset','svg') for f in os.listdir(d)}
for l in open(sys.argv[1]):
    s,i=l.split(); m=[f for h,f in sh.items() if h.startswith(s)]; assert len(m)==1,(s,m); b[m[0]]='/_blob/'+i
json.dump(b,open('blobs.json','w'),indent=1,sort_keys=True); print(len(b),'known; missing:',[f for f in sh.values() if f not in b])
