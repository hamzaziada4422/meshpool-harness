# Independent recomputation of the ORWE DCF to validate the workbook numbers.
shares=665.11; price=23.62
net_debt=274.55; minority=1773.0; non_op=1097.0
rf=0.22; erp=0.1348; bu=0.90; tax=0.225; kd=0.19; wd=0.30; we=0.70
tg=0.05; exm=5.0
bl=bu*(1+(1-tax)*wd/we); ke=rf+bl*erp
wacc=(kd*(1-tax))*wd+ke*we
print('relevered beta %.4f  Ke %.4f  WACC %.4f'%(bl,ke,wacc))
# revenue: FY2026E = 9M26 21380 + Q4E ; Q4 26E = Q4 25 7161 * (1+ growth)
q4_26=7161*(1+0.10); r26=21380+q4_26
print('Q4 26E %.1f  FY26E rev %.1f'%(q4_26,r26))
rev=[r26]
g=[0.11,0.105,0.10,0.095,0.09,0.085,0.08,0.075,0.07]
for x in g: rev.append(rev[-1]*(1+x))
print('FY35E rev %.1f  CAGR %.3f'%(rev[-1],(rev[-1]/rev[0])**(1/9)-1))
ebm=[0.146,0.148,0.150,0.152,0.155,0.155,0.155,0.155,0.155,0.155]
da_pct=[0.0451]+[0.0451-(0.0451-0.042)*i/9 for i in range(1,10)]
capex_pct=[0.045]+[0.040-(0.040-0.035)*i/9 for i in range(1,10)]
ets=[0.24,0.24,0.24,0.23,0.23,0.225,0.225,0.225,0.225,0.225]
dsi=[185,180,175,170,165,160,155,150,150,150]
dso=[82,80,78,76,74,72,70,70,70,70]
dpo=[74,73,73,72,72,72,72,72,72,72]
ebitda=[rev[i]*ebm[i] for i in range(10)]
da=[rev[i]*da_pct[i] for i in range(10)]
ebit=[ebitda[i]-da[i] for i in range(10)]
nopat=[ebit[i]*(1-ets[i]) for i in range(10)]
capex=[rev[i]*capex_pct[i] for i in range(10)]
nwc=[rev[i]*(dsi[i]/365)+rev[i]*(dso[i]/365)-rev[i]*(dpo[i]/365) for i in range(10)]
dnwc=[nwc[0]-0]+[nwc[i]-nwc[i-1] for i in range(1,10)]
fcf=[nopat[i]+da[i]-capex[i]-dnwc[i] for i in range(10)]
disc=[1/(1+wacc)**(i+0.5) for i in range(10)]
pv=[fcf[i]*disc[i] for i in range(10)]
spv=sum(pv)
tvg=fcf[-1]*(1+tg)/(wacc-tg); pvtvg=tvg*disc[-1]
tvm=exm*ebitda[-1]; pvtvm=tvm*disc[-1]
print('\nyr  rev    ebitda  ebit   nopat  capex  dnwc   fcf    disc   pv')
for i in range(10):
    print('FY%d %7.0f %7.0f %7.0f %7.0f %6.0f %6.0f %7.0f %.4f %7.0f'%(2026+i,rev[i],ebitda[i],ebit[i],nopat[i],capex[i],dnwc[i],fcf[i],disc[i],pv[i]))
print('\nSum PV FCF %.0f'%spv)
for label,pvt,tv in [('Gordon',pvtvg,tvg),('Exit',pvtvm,tvm)]:
    ev=spv+pvt; eq=ev-net_debt-minority+non_op; ps=eq/shares
    print('%s: TV %.0f  PV(TV) %.0f  EV %.0f  TVshare %.3f  eq %.0f  /sh %.2f  upside %.1f%%'%(label,tv,pvt,ev,pvt/ev,eq,ps,ps/price-1))
ev_g=spv+pvtvg; ev_m=spv+pvtvm
ps_g=(ev_g-net_debt-minority+non_op)/shares; ps_m=(ev_m-net_debt-minority+non_op)/shares
print('blended /sh %.2f  upside %.1f%%'%((ps_g+ps_m)/2,((ps_g+ps_m)/2)/price-1))
print('implied exit x from Gordon %.2fx'%(tvg/ebitda[-1]))
print('implied g from 5.0x exit %.2f%%'%(100*(wacc-tvm*(wacc-tg)/tvg)))
