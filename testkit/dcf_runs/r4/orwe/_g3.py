import re
import sys

for path in sys.argv[1::2]:
    pass
path = sys.argv[1]
s = open(path).read()
for pat in sys.argv[2:]:
    for m in re.finditer(pat, s):
        print("### ", m.group(0), m.start())
        print(s[max(0, m.start() - 300):m.start() + 2200])
        print("=====")
