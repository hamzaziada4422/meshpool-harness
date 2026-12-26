"""UNFINISHED, measuring only: the app does not use this. What does code itself see when it compares the formula that stands with the proposed one?
    python testkit/formula_ground.py FOLDER    FOLDER/key.json, ask.files.json and ask.result.json of a round (second_reading.py proof)

The rule it is for (not built): shown as a fault = the reader's clear no AND 1, 3 or 4. 2 alone = a fact with both values, without "wrong" or "should".
The rest = a question. The builder gets all, the person at most three, headline figures first.
1 Same cells and figures, other arithmetic: + for -, * for /, the direction of a comparison. Must stay a question: simple for compound interest (the same
  cells and figures too), > for >=, and a whole result with its sign turned (a variance the other way round) when no figure below it changes in size.
2 The proposal takes in a line that nothing else reads.
3 Only a constant factor differs, and the quoted unit stands in the unit, label or heading of that line or input. A half year in a power is a choice.
4 A check that two figures agree starts to hold (not a limit that is kept or broken, and not the check that is itself changed), or a neighbour in the same
  line, or the same figure elsewhere, is worked out as proposed. A first or last period is no neighbour.
Below, 1 compares only the cells and figures, 4 takes any check and neighbour, and "the same figure stands at" is often chance: too loose for the app."""
import json,sys; sys.path[:0]=[__file__.rpartition("/")[0]+"/../app"]
from openpyxl.formula.tokenizer import Tokenizer
from collections import Counter
from engines.sheets import read_model as R
from engines.sheets import graph as G
from engines.sheets.graph import walk
D=sys.argv[1].rstrip("/")+"/"
files=json.load(open(D+"ask.files.json"))
res=json.load(open(D+"ask.result.json")); key=json.load(open(D+"key.json"))
tot=Counter()
for i,k in key.items():
    for p in (res.get(i) or {}).get("said") or []:
        if not isinstance(p,dict): continue
        M=R.Model(files[i]); b=M.b
        try: g=R._point(M,p,())
        except Exception as e: continue
        f=next((f for f in res[i]["found"] if f["proved"] and f["where"].split(":")[0]==g.cells[0].where.split(":")[0]),None)
        if not f or g.why or g.cells[0].tree is None: continue
        x=g.cells[0]; R._weigh(M,g); new=g.new[x.key][2]
        leaves=lambda t: Counter(q[:6] if q[0]=="r" else ("n",q[1]) for q in walk(t) if q[0]=="r" or q[0]=="n" and q[1] not in (0,1))
        cells=lambda t:{y.key for q in walk(t) if q[0]=="r" for y in b.inside(b._clip(q))}
        why=[]
        a,z=leaves(x.tree),leaves(new)
        if a==z: why.append("OPERATOR ONLY")
        elif {q for q in a if q[0]=="r"}=={q for q in z if q[0]=="r"}: why.append("constant only")
        extra=cells(new)-cells(x.tree)
        orphan=[b.cells[q].where for q in extra if q in b.cells and not b.readers(q)]
        if orphan: why.append("reads a line nothing read: "+orphan[0])
        ch=[c.where for c in M.checks if G.verdict(M.m.v.get(c.key)) is False and G.verdict(g.got.get(c.key,M.m.v.get(c.key))) is True]
        if ch: why.append("a check closes: "+ch[0])
        far=lambda t,y:G._far(__import__("types").SimpleNamespace(tree=t,sheet=y.sheet,r=y.r,c=y.c))
        nb=[y.where for y in b.formulas if y.tree is not None and y.key not in g.new and y.sheet==x.sheet and (y.r==x.r and abs(y.c-x.c)==1 or y.c==x.c and abs(y.r-x.r)==1) and far(y.tree,y)==far(new,x)]
        if nb: why.append("its neighbour is worked out as proposed: "+nb[0])
        v=g.got.get(x.key)
        same=[y.where for y in b.cells.values() if isinstance(v,(int,float)) and not isinstance(v,bool) and isinstance(y.v,(int,float)) and not isinstance(y.v,bool) and y.key not in g.new and y.tree is not None and abs(y.v-v)<=1e-9*max(1,abs(v)) and y.key not in g.got] 
        if same: why.append("the same figure stands at "+same[0])
        print(i,k["kind"].upper() if k["kind"]=="good" else "",k["name"],"|",b.label(x),"|",f["said"],"->",f.get("should"),"|"," ; ".join(why) or "NOTHING THAT CODE SEES")
        tot[k["kind"],"nothing" if not [w for w in why if w!="constant only"] and "constant only" not in why else "constant only" if why==["constant only"] else "seen"]+=1
print(tot)
