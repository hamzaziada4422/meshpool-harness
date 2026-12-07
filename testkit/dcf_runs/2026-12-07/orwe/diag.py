# Diagnosis: with EGP rf 22% the nominal growth must be inflation (EGP), not 9%.
# Egypt long-run nominal growth = real ~4% + inflation ~12-13% = ~16%. Also the
# risk-free 22% is a DISTRESSED/very long yield; the 1Y T-bill is ~22-24% too.
# Check consistency: value in EGP with WACC 24.7% and g 5% -> multiple = 1/(wacc-g)
# = 5.06x FCF, which is far too low for a growing company. The issue: g must be
# close to Egypt nominal GDP growth (~15%), not 5%.
wacc=0.2474
for g in [0.05,0.10,0.13,0.15]:
    print('g %.0f%% -> 1/(wacc-g) = %.2fx'%(g*100,1/(wacc-g)))
# But g cannot exceed long-run; Egypt inflation target 7%+-2 by 2028, real 4.5% => ~11.5%
# Use g=11.5% and wacc ~24.7%
print()
for g in [0.11,0.115,0.12]:
    print('g %.1f%% -> terminal FCF multiple %.2fx'%(g*100,1/(wacc-g)))
