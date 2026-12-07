shares=665.11; price=23.62
net_debt=274.55; minority=1773.0; non_op=1097.0
tax=0.225; wacc=0.2474; tg=0.05; exm=5.0
# revenue: FY26E = 9M26 21380 + Q4 26E
q4_25=7161.0
q4_26=q4_25*1.10
rev=[21380+q4_26]
g=[0.11,0.105,0.10,0.095,0.09,0.085,0.08,0.075,0.07]
for x in g: rev.append(rev[-1]*(1+x))
ebm=[0.146,0.148,0.150,0.152,0.155,0.155,0.155,0.155,0.155,0.155]
da_p=[0.0451]+[0.0451-(0.0451-0.042)*i/9 for i in range(1,10)]
cx_p=[0.045]+[0.040-(0.040-0.035)*i/9 for i in range(1,10)]
ets=[0.24,0.24,0.24,0.23,0.23,0.225,0.225,0.225,0.225,0.225]
dsi=[185,180,175,170,165,160,155,150,150,150]
dso=[82,80,78,76,74,72,70,70,70,70]
dpo=[74,73,73,72,72,72,72,72,72,72]
ebitda=[rev[i]*ebm[i] for i in range(10)]
da=[rev[i]*da_p[i] for i in range(10)]
ebit=[ebitda[i]-da[i] for i in range(10)]
nopat=[ebit[i]*(1-ets[i]) for i in range(10)]
capex=[rev[i]*cx_p[i] for i in range(10)]
nwc=[rev[i]*(dsi[i]/365)+rev[i]*(dso[i]/365)-rev[i]*(dpo[i]/365) for i in range(10)]
dnwc=[nwc[0]-0]+[nwc[i]-nwc[i-1] for i in range(1,10)]
fcf=[nopat[i]+da[i]-capex[i]-dnwc[i] for i in range(10)]
disc=[1/(1+wacc)**(i+0.5) for i in range(10)]
pv=[fcf[i]*disc[i] for i in range(10)]
spv=sum(pv)
tvg=fcf[-1]*(1+tg)/(wacc-tg); pvg=tvg*disc[-1]
tvm=exm*ebitda[-1]; pvm=tvm*disc[-1]
print('yr      rev  EBITDA  margin   EBIT  NOPAT  capex   dNWC    FCF    disc      PV')
for i in range(10):
    print('FY%d %8.0f %7.0f %6.1f%% %6.0f %6.0f %6.0f %7.0f %7.0f %.4f %7.0f'%(2026+i,rev[i],ebitda[i],ebm[i]*100,ebit[i],nopat[i],capex[i],dnwc[i],fcf[i],disc[i],pv[i]))
print('revenue CAGR FY26E-35E %.2f%%'%(((rev[-1]/rev[0])**(1/9)-1)*100))
print('FY26E rev growth vs FY25 %.1f%%'%((rev[0]/26623-1)*100))
print('sum PV FCF %.0f'%spv)
res={}
for lab,pvt,tv in [('Gordon',pvg,tvg),('Exit 5.0x',pvm,tvm)]:
    ev=spv+pvt; eq=ev-net_debt-minority+non_op; ps=eq/shares
    res[lab]=(tv,pvt,ev,eq,ps)
    print('%-9s TV %8.0f  PV(TV) %8.0f  EV %8.0f  TV%% %4.1f  eq %8.0f  /sh %6.2f  up %5.1f%%'%(lab,tv,pvt,ev,pvt/ev*100,eq,ps,ps/price*100-100))
bl_ps=(res['Gordon'][4]+res['Exit 5.0x'][4])/2
print('blended /sh %.2f  upside %.1f%%'%(bl_ps,bl_ps/price*100-100))
print('implied exit x (Gordon) %.2fx'%(tvg/ebitda[-1]))
# implied g from 5.0x TV
g_imp=wacc-(tvm*(1+tg)/tvg) if False else None
# from TV_exit = FCF35*(1+g)/(wacc-g) -> solve
F=fcf[-1]; TV=tvm
gimpl=(TV*wacc-F)/(TV+F)
print('implied perpetuity g from 5.0x exit %.2f%%'%(gimpl*100))
print('Net debt/EBITDA FY25: %.2fx'%(1455/3576))
print('EV/EBITDA implied on current price: %.2fx'%(((price*shares)+net_debt+minority-non_op)/3576))
