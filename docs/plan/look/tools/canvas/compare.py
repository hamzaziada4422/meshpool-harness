"""compare.py AREA PREFIX: drawn/ against /tmp/mp-look/shots/AREA (Main = Home for system)."""
import sys,os
from PIL import Image,ImageChops
a,p=sys.argv[1],(sys.argv[2:] or [''])[0]
for f in sorted(os.listdir(f'/tmp/mp-look/shots/{a}')):
    n='Main.png' if (a,f)==('system','Home.png') else p+f
    if not os.path.exists('drawn/'+n): print('no board for',f); continue
    x,y=(Image.open(q).convert('RGB') for q in ('drawn/'+n,f'/tmp/mp-look/shots/{a}/{f}'))
    d=ImageChops.difference(x,y) if x.size==y.size else None
    print(n,'SIZE' if d is None else 'same' if not d.getbbox() else (d.getbbox(),sum(1 for v in d.convert('L').getdata() if v>16)))
