import re
import sys

path = "/Users/user/harvey/dcf-bench-r4-20261208-001429/app/engines/sheets/scanned.py"
s = open(path).read()
for pat in sys.argv[1:]:
    for m in re.finditer(pat, s):
        print("### ", m.group(0), m.start())
        print(s[max(0, m.start() - 1500):m.start() + 1500])
        print("=====")
