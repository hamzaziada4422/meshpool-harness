import os

p = "/Users/user/harvey/dcf-bench-r4-20261208-001429/app/engines/sheets"
for f in sorted(os.listdir(p)):
    print(f, os.path.getsize(os.path.join(p, f)))
