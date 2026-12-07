shares=665.11; price=23.62
net_debt=274.55; minority=1773.0; non_op=1097.0
tax=0.225
# Corrected WACC: EGP nominal. Egypt risk enters ONCE through the ERP.
# Risk-free = normalised Egypt real+inflation long bond, but the ERP already
# carries country risk, so use the Egypt 10Y yield and the Egypt TOTAL ERP is
# double counting. Standard Damodaran practice: rf in the SAME currency as cash
# flows (EGP 10Y ~ 22%) and ERP for Egypt = mature 4.2% only if cash flows are
# in EGP and the rf already reflects Egypt risk. Use ERP = 4.2% mature + a
# company-specific premium, i.e. rf 22% + beta*4.2% + small size premium.
rf=0.22; erp_mature=0.042; bu=0.90; size=0.02; kd=0.19; wd=0.30; we=0.70
bl=bu*(1+(1-tax)*wd/we); ke=rf+bl*erp_mature+size
wacc=(kd*(1-tax))*wd+ke*we
print('ALT: relevered beta %.3f Ke %.3f WACC %.3f'%(bl,ke,wacc))
# main: use Egypt total ERP 13.48% but then rf must be the MATURE (USD) rf
# adjusted - i.e. build in USD terms. Cleanest: value in USD-equivalent.
rf_us=0.042; erp_eg=0.1348
ke_us=rf_us+bu*erp_eg
wacc_us=ke_us*we+(0.09*(1-0.10))*wd
print('USD build: Ke %.3f  WACC_usd %.3f'%(ke_us,wacc_us))
