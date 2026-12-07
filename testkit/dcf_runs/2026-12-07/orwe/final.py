shares=665.11; price=23.62
net_debt=274.55; minority=1773.0; non_op=1097.0
tax=0.225; rf=0.22; erp=0.042; size=0.02; bu=0.90; kd=0.19; wd=0.30; we=0.70
tg=0.05; exm=5.0
bl=bu*(1+(1-tax)*wd/we); ke=rf+bl*erp+size
wacc=(kd*(1-tax))*wd+ke*we
print('beta_u %.3f  beta_l %.3f  Ke %.2f%%  Kd_at %.2f%%  WACC %.2f%%'%(bu,bl,ke*100,kd*(1-tax)*100,wacc*100))
