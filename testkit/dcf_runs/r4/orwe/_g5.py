import sys

path = "/Users/user/harvey/dcf-bench-r4-20261208-001429/app/engines/sheets/builder.py"
s = open(path).read()
for a in sys.argv[1:]:
    i = s.find(a)
    print("###", a, i)
    print(s[i:i + 2600] if i >= 0 else "")
